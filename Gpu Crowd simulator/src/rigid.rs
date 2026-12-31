use bytemuck::{Pod, Zeroable};
use serde::{Deserialize, Serialize};
use std::{mem, sync::mpsc};
use wgpu::util::DeviceExt;
use crate::collision::{self, build_bvh, BvhNode, GEOMETRY_LIMIT};

#[derive(Clone, Deserialize, Serialize)]
pub(crate) struct RigidInput {
    pub frames: u32,
    pub dt: f32,
    pub gravity: f32,
    #[serde(default = "default_substeps")]
    pub substeps: u32,
    #[serde(default = "default_iterations")]
    pub iterations: u32,
    #[serde(default = "default_restitution")]
    pub restitution: f32,
    #[serde(default = "default_friction")]
    pub friction: f32,
    pub bodies: Vec<RigidBodyInput>,
    #[serde(default)]
    pub colliders: Vec<Vec<Mesh>>,
    #[serde(default)]
    pub floor: Option<f32>,
    #[serde(default)]
    pub explosions: Vec<Explosion>,
}

#[derive(Clone, Deserialize, Serialize)]
pub(crate) struct RigidBodyInput {
    pub position: [f32; 3],
    pub rotation: [f32; 4],
    pub velocity: [f32; 3],
    pub angular_velocity: [f32; 3],
    /// Oriented box collision proxy; source meshes are not rigid-body collision shapes.
    pub half_extents: [f32; 3],
    pub mass: f32,
    #[serde(default)]
    pub start: u32,
    #[serde(default = "default_end")]
    pub end: u32,
}

#[derive(Clone, Deserialize, Serialize)]
pub(crate) struct Mesh {
    pub triangles: Vec<[[f32; 3]; 3]>,
    #[serde(default)]
    pub previous: Option<Vec<[[f32; 3]; 3]>>,
    #[serde(default)]
    pub collection: usize,
    #[serde(default)]
    pub vertex_count: usize,
}

#[derive(Clone, Deserialize, Serialize)]
pub(crate) struct Explosion {
    pub frame: u32,
    pub position: [f32; 2],
    pub radius: f32,
    pub strength: f32,
    pub speed: f32,
    pub upward: f32,
    pub falloff: f32,
}

#[derive(Serialize)]
pub(crate) struct RigidOutput {
    pub adapter: String,
    pub frames: Vec<Vec<[f32; 13]>>,
}

fn default_substeps() -> u32 { 4 }
fn default_iterations() -> u32 { 4 }
fn default_restitution() -> f32 { 0.3 }
fn default_friction() -> f32 { 0.5 }
fn default_end() -> u32 { u32::MAX }

#[repr(C)]
#[derive(Clone, Copy, Pod, Zeroable)]
struct GpuBody {
    position: [f32; 4],
    rotation: [f32; 4],
    velocity: [f32; 4],
    angular_velocity: [f32; 4],
    extents_mass: [f32; 4],
    active: [u32; 4],
}

#[repr(C)]
#[derive(Clone, Copy, Pod, Zeroable)]
struct Params {
    count: u32,
    buckets: u32,
    frame: u32,
    triangle_count: u32,
    grid_cell: f32,
    dt: f32,
    gravity: f32,
    restitution: f32,
    friction: f32,
    floor: f32,
    has_floor: u32,
    blast_count: u32,
    triangles_offset: u32,
    nodes_offset: u32,
    node_count: u32,
    hash_size: u32,
}

#[derive(Clone, Copy)]
struct Triangle {
    points: [[f32; 3]; 3],
    velocity: [f32; 3],
    bounds_min: [f32; 3],
    bounds_max: [f32; 3],
    centroid: [f32; 3],
}

fn finite3(value: &[f32; 3]) -> bool { value.iter().all(|v| v.is_finite()) }

fn validate(input: &RigidInput) -> Result<(Vec<GpuBody>, u32), String> {
    if input.frames == 0 || input.frames > 2000
        || input.bodies.is_empty() || input.bodies.len() > 16_384
        || input.bodies.len().saturating_mul(input.frames as usize) > 4_000_000
    {
        return Err("Rigid solver limits: 1..=16,384 bodies, 1..=2,000 frames, and at most 4,000,000 body-frames".into());
    }
    if !input.dt.is_finite() || input.dt <= 0.0 || input.dt > 1.0
        || !input.gravity.is_finite()
        || input.gravity.abs() > 1.0e5
        || !(1..=16).contains(&input.substeps)
        || !(1..=16).contains(&input.iterations)
        || !input.restitution.is_finite() || !(0.0..=1.0).contains(&input.restitution)
        || !input.friction.is_finite() || !(0.0..=2.0).contains(&input.friction)
        || input.floor.map_or(false, |h| !h.is_finite())
    {
        return Err("Rigid solver parameters must be finite: dt in (0,1], |gravity| <= 1e5, substeps/iterations in 1..=16, restitution in [0,1], friction in [0,2]".into());
    }
    if input.colliders.len() != 0 && input.colliders.len() != 1 && input.colliders.len() != input.frames as usize {
        return Err("Rigid collider snapshots must be empty, contain one static entry, or one entry per frame".into());
    }
    if input.colliders.iter().any(|frame| {
        let mut counts = [[0usize; 2]; 4];
        frame.iter().any(|mesh| {
            if mesh.collection >= counts.len() { return true; }
            counts[mesh.collection][0] += mesh.triangles.len();
            counts[mesh.collection][1] += mesh.vertex_count;
            mesh.triangles.is_empty()
            || counts[mesh.collection].iter().any(|&count| count > GEOMETRY_LIMIT)
            || mesh.triangles.iter().flatten().flatten().any(|v| !v.is_finite() || v.abs() > 1.0e6)
            || mesh.previous.as_ref().map_or(false, |prev| {
                prev.len() != mesh.triangles.len()
                    || prev.iter().flatten().flatten().any(|v| !v.is_finite() || v.abs() > 1.0e6)
            })
        })
    }) {
        return Err("Rigid meshes require finite nonempty meshes and at most 1,000,000 vertices and 1,000,000 triangles per collection per frame (collections 0..=3); previous triangles must match topology".into());
    }
    if input.explosions.iter().any(|blast| {
        !blast.position.iter().all(|v| v.is_finite())
            || blast.position.iter().any(|v| v.abs() > 1.0e6)
            || ![blast.radius, blast.strength, blast.speed, blast.upward, blast.falloff].iter().all(|v| v.is_finite())
            || blast.radius <= 0.0 || blast.radius > 1.0e6
            || blast.strength < 0.0 || blast.strength > 1.0e5
            || blast.speed < 0.0 || blast.speed > 1.0e5
            || blast.upward.abs() > 1.0e5
            || blast.falloff < 0.0 || blast.falloff > 32.0 || blast.frame >= input.frames
    }) {
        return Err("Rigid explosions need finite bounded values, positive radius, nonnegative strength/speed/falloff, and frame < frames".into());
    }

    let mut bodies = Vec::with_capacity(input.bodies.len());
    for (index, body) in input.bodies.iter().enumerate() {
        let q2: f32 = body.rotation.iter().map(|v| v * v).sum();
        if !finite3(&body.position) || !finite3(&body.velocity) || !finite3(&body.angular_velocity)
            || !finite3(&body.half_extents)
            || body.rotation.iter().any(|v| !v.is_finite())
            || !body.mass.is_finite() || !(1.0e-6..=1.0e10).contains(&body.mass)
            || body.position.iter().any(|v| v.abs() > 1.0e6)
            || body.velocity.iter().any(|v| v.abs() > 1.0e5)
            || body.angular_velocity.iter().any(|v| v.abs() > 1.0e4)
            || body.half_extents.iter().any(|v| *v < 0.005 || *v > 1.0e5)
            || !q2.is_finite() || q2 < 1.0e-8
        {
            return Err(format!("Rigid body {index} exceeds solver precision bounds: positions <= 1e6, linear speed <= 1e5, angular speed <= 1e4, mass 1e-6..=1e10, and half-extents 0.005..=1e5"));
        }
        let end = if body.end == u32::MAX { input.frames } else { body.end.min(input.frames) };
        if body.start >= end || body.start >= input.frames {
            return Err(format!("Rigid body {index} needs start < end <= frames"));
        }
        let norm = q2.sqrt();
        let q = body.rotation.map(|v| v / norm);
        bodies.push(GpuBody {
            position: [body.position[0], body.position[1], body.position[2], 0.0],
            rotation: q,
            velocity: [body.velocity[0], body.velocity[1], body.velocity[2], 0.0],
            angular_velocity: [body.angular_velocity[0], body.angular_velocity[1], body.angular_velocity[2], 0.0],
            extents_mass: [body.half_extents[0], body.half_extents[1], body.half_extents[2], body.mass],
            active: [body.start, end, u32::MAX, 0],
        });
    }
    let mut frame_blast_speeds = vec![0.0_f32; input.frames as usize];
    for blast in &input.explosions {
        frame_blast_speeds[blast.frame as usize] +=
            (blast.speed * blast.strength).hypot(blast.upward * blast.strength);
    }
    let mut substeps = input.substeps;
    for (index, (input_body, gpu_body)) in input.bodies.iter().zip(&bodies).enumerate() {
        let end = gpu_body.active[1];
        let blast_speed = frame_blast_speeds[input_body.start as usize..end as usize]
            .iter().copied().fold(0.0_f32, f32::max);
        let e = gpu_body.extents_mass;
        let radius = (e[0] * e[0] + e[1] * e[1] + e[2] * e[2]).sqrt();
        let min_extent = e[0].min(e[1]).min(e[2]);
        let speed = gpu_body.velocity[..3].iter().map(|v| v * v).sum::<f32>().sqrt();
        let angular_speed = gpu_body.angular_velocity[..3].iter().map(|v| v * v).sum::<f32>().sqrt();
        let frame_travel = (speed + angular_speed * radius + blast_speed
            + input.gravity.abs() * input.dt) * input.dt;
        let required = (frame_travel / (2.0 * min_extent).max(0.01)).ceil() as u32;
        substeps = substeps.max(required);
        if substeps > 64 {
            return Err(format!("Rigid body {index} motion exceeds the conservative swept-contact bound at 64 internal substeps; reduce dt/velocity/blast strength or use larger collision proxies"));
        }
    }
    Ok((bodies, substeps))
}

fn flatten_meshes(meshes: &[Mesh], previous_frame: &[Mesh], dt: f32) -> Vec<Triangle> {
    let mut result = Vec::new();
    for (mesh_index, mesh) in meshes.iter().enumerate() {
        let old = mesh.previous.as_ref().or_else(|| previous_frame.get(mesh_index).map(|m| &m.triangles));
        for (index, points) in mesh.triangles.iter().enumerate() {
            let prior = old.and_then(|triangles| triangles.get(index));
            let mut velocity = [0.0; 3];
            if let Some(previous) = prior {
                for axis in 0..3 {
                    velocity[axis] = (points.iter().map(|p| p[axis]).sum::<f32>()
                        - previous.iter().map(|p| p[axis]).sum::<f32>()) / (3.0 * dt);
                }
            }
            let mut bounds_min = [f32::INFINITY; 3];
            let mut bounds_max = [f32::NEG_INFINITY; 3];
            let mut centroid = [0.0; 3];
            for point in points {
                for axis in 0..3 {
                    bounds_min[axis] = bounds_min[axis].min(point[axis]);
                    bounds_max[axis] = bounds_max[axis].max(point[axis]);
                    centroid[axis] += point[axis] / 3.0;
                }
            }
            result.push(Triangle { points: *points, velocity, bounds_min, bounds_max, centroid });
        }
    }
    result
}

fn scene_data(triangles: &[Triangle], nodes: &[BvhNode], blasts: &[Explosion], frame: u32) -> (Vec<[f32; 4]>, u32, u32, u32) {
    let tri_start = 0;
    let node_start = triangles.len() * 4;
    let blast_start = node_start + nodes.len() * 2;
    let mut data = vec![[0.0; 4]; blast_start + blasts.len() * 2];
    for (index, tri) in triangles.iter().enumerate() {
        for vertex in 0..3 { data[tri_start + index * 4 + vertex] = [tri.points[vertex][0], tri.points[vertex][1], tri.points[vertex][2], 0.0]; }
        data[tri_start + index * 4 + 3] = [tri.velocity[0], tri.velocity[1], tri.velocity[2], 0.0];
    }
    for (index, node) in nodes.iter().enumerate() {
        data[node_start + index * 2] = [node.min[0], node.min[1], node.min[2], node.left as f32];
        data[node_start + index * 2 + 1] = [node.max[0], node.max[1], node.max[2], node.right as f32];
    }
    let mut blast_count = 0;
    for blast in blasts.iter().filter(|blast| blast.frame == frame) {
        data[blast_start + blast_count * 2] = [blast.position[0], blast.position[1], blast.radius, blast.strength];
        data[blast_start + blast_count * 2 + 1] = [blast.speed, blast.upward, blast.falloff, frame as f32];
        blast_count += 1;
    }
    (data, triangles.len() as u32, nodes.len() as u32, blast_count as u32)
}

fn state_frame(bodies: &[GpuBody]) -> Vec<[f32; 13]> {
    bodies.iter().map(|body| [
        body.position[0], body.position[1], body.position[2],
        body.rotation[0], body.rotation[1], body.rotation[2], body.rotation[3],
        body.velocity[0], body.velocity[1], body.velocity[2],
        body.angular_velocity[0], body.angular_velocity[1], body.angular_velocity[2],
    ]).collect()
}

pub(crate) async fn run(input: RigidInput) -> Result<RigidOutput, String> {
    let (initial, substeps) = validate(&input)?;
    let instance = wgpu::Instance::default();
    let adapter = instance.request_adapter(&wgpu::RequestAdapterOptions {
        power_preference: wgpu::PowerPreference::HighPerformance,
        compatible_surface: None,
        force_fallback_adapter: false,
    }).await.ok_or("No compatible GPU compute adapter was found")?;
    let info = adapter.get_info();
    if info.device_type == wgpu::DeviceType::Cpu {
        return Err(format!("GPU required; adapter {} is software", info.name));
    }
    let scene_max = input.colliders.iter().map(|frame| frame.iter().map(|mesh| mesh.triangles.len()).sum::<usize>())
        .max().unwrap_or(0);
    let scene_words = (scene_max * 4 + scene_max.saturating_mul(2).saturating_sub(1) * 2
        + input.explosions.len() * 2).max(2);
    let (device, queue) = adapter.request_device(&wgpu::DeviceDescriptor {
        label: Some("Rigid GPU solver"),
        required_features: wgpu::Features::empty(),
        required_limits: collision::storage_limits(&adapter, (scene_words * 16) as u64)?,
    }, None).await.map_err(|e| format!("Could not open GPU: {e}"))?;
    let buckets = (initial.len().saturating_mul(4).next_power_of_two()).max(256);
    let grid_cell = initial.iter().map(|body| {
        let e = body.extents_mass;
        (e[0] * e[0] + e[1] * e[1] + e[2] * e[2]).sqrt()
    }).fold(0.01_f32, f32::max) * 2.25;
    let grid_words = buckets * 2 + initial.len();
    let mut initial_grid = vec![u32::MAX; grid_words];
    initial_grid[buckets + initial.len()] = 0;
    let make_buffer = |label, bytes: &[u8], usage| device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
        label: Some(label), contents: bytes, usage,
    });
    let usage = wgpu::BufferUsages::STORAGE | wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::COPY_SRC;
    let a = make_buffer("rigid bodies A", bytemuck::cast_slice(&initial), usage);
    let b = make_buffer("rigid bodies B", bytemuck::cast_slice(&initial), usage);
    let hash = make_buffer("rigid spatial hash", bytemuck::cast_slice(&initial_grid), usage);
    let scene = device.create_buffer(&wgpu::BufferDescriptor {
        label: Some("rigid scene BVH and blasts"), size: (scene_words * 16) as u64,
        usage, mapped_at_creation: false,
    });
    let uniform = Params {
        count: initial.len() as u32, buckets: buckets as u32, frame: 0,
        triangle_count: 0, grid_cell, dt: 0.0, gravity: input.gravity,
        restitution: input.restitution, friction: input.friction,
        floor: input.floor.unwrap_or(0.0), has_floor: input.floor.is_some() as u32,
        blast_count: 0, triangles_offset: 0, nodes_offset: 0, node_count: 0,
        hash_size: grid_words as u32,
    };
    let params = make_buffer("rigid parameters", bytemuck::bytes_of(&uniform),
        wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST);
    let readback_size = initial.len() * mem::size_of::<GpuBody>();
    let readback = device.create_buffer(&wgpu::BufferDescriptor {
        label: Some("rigid readback"), size: (readback_size + mem::size_of::<u32>()) as u64,
        usage: wgpu::BufferUsages::MAP_READ | wgpu::BufferUsages::COPY_DST, mapped_at_creation: false,
    });
    let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
        label: Some("rigid OBB contacts"), source: wgpu::ShaderSource::Wgsl(include_str!("rigid.wgsl").into()),
    });
    let layouts = [
        ("clear_hash", "clear_hash"),
        ("build_hash", "build_hash"),
        ("integrate", "integrate"),
        ("solve", "solve"),
    ];
    let pipelines: Vec<_> = layouts.iter().map(|(label, entry)| device.create_compute_pipeline(
        &wgpu::ComputePipelineDescriptor { label: Some(label), layout: None, module: &shader, entry_point: entry }
    )).collect();
    let bind_groups = [
        (&a, &b), (&b, &a)
    ].map(|(src, dst)| {
        let layout = pipelines[3].get_bind_group_layout(0);
        device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("rigid solver bindings"), layout: &layout,
            entries: &[
                wgpu::BindGroupEntry { binding: 0, resource: src.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 1, resource: dst.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 2, resource: hash.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 3, resource: scene.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 4, resource: params.as_entire_binding() },
            ],
        })
    });
    let clear_layout = pipelines[0].get_bind_group_layout(0);
    let clear_bind = device.create_bind_group(&wgpu::BindGroupDescriptor {
        label: Some("rigid clear bindings"), layout: &clear_layout,
        entries: &[
            wgpu::BindGroupEntry { binding: 2, resource: hash.as_entire_binding() },
            wgpu::BindGroupEntry { binding: 4, resource: params.as_entire_binding() },
        ],
    });
    let build_layout = pipelines[1].get_bind_group_layout(0);
    let build_bind_groups = [&a, &b].map(|src| device.create_bind_group(&wgpu::BindGroupDescriptor {
        label: Some("rigid hash build bindings"), layout: &build_layout,
        entries: &[
            wgpu::BindGroupEntry { binding: 0, resource: src.as_entire_binding() },
            wgpu::BindGroupEntry { binding: 2, resource: hash.as_entire_binding() },
            wgpu::BindGroupEntry { binding: 4, resource: params.as_entire_binding() },
        ],
    }));
    let integrate_layout = pipelines[2].get_bind_group_layout(0);
    let integrate_bind_groups = [(&a, &b), (&b, &a)].map(|(src, dst)| device.create_bind_group(
        &wgpu::BindGroupDescriptor {
            label: Some("rigid integrate bindings"), layout: &integrate_layout,
            entries: &[
                wgpu::BindGroupEntry { binding: 0, resource: src.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 1, resource: dst.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 3, resource: scene.as_entire_binding() },
                wgpu::BindGroupEntry { binding: 4, resource: params.as_entire_binding() },
            ],
        }
    ));
    let mut frames = Vec::with_capacity(input.frames as usize);
    let mut source_index = 0usize;
    let mut current_state = initial.clone();
    for frame in 0..input.frames {
        let current = collision::frame(&input.colliders, frame);
        let previous = collision::frame(&input.colliders, frame.saturating_sub(1));
        let triangles = flatten_meshes(current, previous, input.dt);
        let blast_speed: f32 = input.explosions.iter().filter(|blast| blast.frame == frame)
            .map(|blast| (blast.speed * blast.strength).hypot(blast.upward * blast.strength)).sum();
        let surface_speed = triangles.iter().map(|tri| {
            tri.velocity.iter().map(|value| value * value).sum::<f32>().sqrt()
        }).fold(0.0_f32, f32::max);
        let mut frame_substeps = substeps;
        for (index, body) in current_state.iter().enumerate() {
            if frame < body.active[0] || frame >= body.active[1] { continue; }
            let radius = body.extents_mass[..3].iter().map(|value| value * value).sum::<f32>().sqrt();
            let min_extent = body.extents_mass[0].min(body.extents_mass[1]).min(body.extents_mass[2]);
            let speed = body.velocity[..3].iter().map(|value| value * value).sum::<f32>().sqrt();
            let angular_speed = body.angular_velocity[..3].iter().map(|value| value * value).sum::<f32>().sqrt();
            let travel = (speed + angular_speed * radius + blast_speed + surface_speed
                + input.gravity.abs() * input.dt) * input.dt;
            frame_substeps = frame_substeps.max((travel / (2.0 * min_extent).max(0.01)).ceil() as u32);
            if frame_substeps > 64 {
                return Err(format!("Rigid body {index} at frame {frame} exceeds the runtime swept-contact bound at 64 internal substeps; reduce dt, blast strength, collider speed, or use larger collision proxies"));
            }
        }
        let nodes = build_bvh(triangles.iter().map(|tri| (tri.bounds_min, tri.bounds_max, tri.centroid)));
        let (mut scene_values, triangle_count, node_count, blast_count) =
            scene_data(&triangles, &nodes, &input.explosions, frame);
        scene_values.resize(scene_max * 4 + scene_max.saturating_mul(2).saturating_sub(1) * 2
            + input.explosions.len() * 2, [0.0; 4]);
        if !scene_values.is_empty() { queue.write_buffer(&scene, 0, bytemuck::cast_slice(&scene_values)); }
        let mut p = uniform;
        p.frame = frame;
        p.triangle_count = triangle_count;
        p.node_count = node_count;
        p.blast_count = blast_count;
        p.nodes_offset = (triangle_count * 4) as u32;
        p.dt = if frame == 0 { 0.0 } else { input.dt / frame_substeps as f32 };
        p.triangles_offset = 0;
        queue.write_buffer(&params, 0, bytemuck::bytes_of(&p));
        let mut encoder = device.create_command_encoder(&wgpu::CommandEncoderDescriptor { label: Some("rigid frame") });
        if frame > 0 {
            for _ in 0..frame_substeps {
                {
                    let mut pass = encoder.begin_compute_pass(&wgpu::ComputePassDescriptor { label: Some("integrate rigid bodies"), timestamp_writes: None });
                    pass.set_pipeline(&pipelines[2]);
                    pass.set_bind_group(0, &integrate_bind_groups[source_index], &[]);
                    pass.dispatch_workgroups((p.count + 63) / 64, 1, 1);
                }
                source_index = 1 - source_index;
                p.dt = input.dt / frame_substeps as f32;
                queue.write_buffer(&params, 0, bytemuck::bytes_of(&p));
                for _ in 0..input.iterations {
                    {
                        let mut pass = encoder.begin_compute_pass(&wgpu::ComputePassDescriptor { label: Some("clear rigid hash"), timestamp_writes: None });
                        pass.set_pipeline(&pipelines[0]); pass.set_bind_group(0, &clear_bind, &[]);
                        pass.dispatch_workgroups((p.hash_size + 63) / 64, 1, 1);
                    }
                    {
                        let mut pass = encoder.begin_compute_pass(&wgpu::ComputePassDescriptor { label: Some("build rigid hash"), timestamp_writes: None });
                        pass.set_pipeline(&pipelines[1]); pass.set_bind_group(0, &build_bind_groups[source_index], &[]);
                        pass.dispatch_workgroups((p.count + 63) / 64, 1, 1);
                    }
                    {
                        let mut pass = encoder.begin_compute_pass(&wgpu::ComputePassDescriptor { label: Some("solve rigid contacts"), timestamp_writes: None });
                        pass.set_pipeline(&pipelines[3]);
                        pass.set_bind_group(0, &bind_groups[source_index], &[]);
                        pass.dispatch_workgroups((p.count + 63) / 64, 1, 1);
                    }
                    source_index = 1 - source_index;
                }
            }
        } else {
            {
                let mut pass = encoder.begin_compute_pass(&wgpu::ComputePassDescriptor { label: Some("apply initial blasts"), timestamp_writes: None });
                pass.set_pipeline(&pipelines[2]);
                pass.set_bind_group(0, &integrate_bind_groups[source_index], &[]);
                pass.dispatch_workgroups((p.count + 63) / 64, 1, 1);
            }
            source_index = 1 - source_index;
            p.dt = 0.0;
            queue.write_buffer(&params, 0, bytemuck::bytes_of(&p));
            for _ in 0..input.iterations {
                {
                    let mut pass = encoder.begin_compute_pass(&wgpu::ComputePassDescriptor { label: Some("clear rigid hash"), timestamp_writes: None });
                    pass.set_pipeline(&pipelines[0]); pass.set_bind_group(0, &clear_bind, &[]);
                    pass.dispatch_workgroups((p.hash_size + 63) / 64, 1, 1);
                }
                {
                    let mut pass = encoder.begin_compute_pass(&wgpu::ComputePassDescriptor { label: Some("build rigid hash"), timestamp_writes: None });
                    pass.set_pipeline(&pipelines[1]); pass.set_bind_group(0, &build_bind_groups[source_index], &[]);
                    pass.dispatch_workgroups((p.count + 63) / 64, 1, 1);
                }
                {
                    let mut pass = encoder.begin_compute_pass(&wgpu::ComputePassDescriptor { label: Some("solve initial rigid contacts"), timestamp_writes: None });
                    pass.set_pipeline(&pipelines[3]); pass.set_bind_group(0, &bind_groups[source_index], &[]);
                    pass.dispatch_workgroups((p.count + 63) / 64, 1, 1);
                }
                source_index = 1 - source_index;
            }
        }
        let result_buffer = if source_index == 0 { &a } else { &b };
        encoder.copy_buffer_to_buffer(result_buffer, 0, &readback, 0, readback_size as u64);
        encoder.copy_buffer_to_buffer(
            &hash, ((buckets + initial.len()) * mem::size_of::<u32>()) as u64,
            &readback, readback_size as u64, mem::size_of::<u32>() as u64,
        );
        queue.submit(Some(encoder.finish()));
        let slice = readback.slice(..);
        let (sender, receiver) = mpsc::channel();
        slice.map_async(wgpu::MapMode::Read, move |result| { let _ = sender.send(result); });
        device.poll(wgpu::Maintain::Wait);
        receiver.recv().map_err(|e| format!("Rigid GPU readback failed: {e}"))?
            .map_err(|e| format!("Rigid GPU readback failed: {e}"))?;
        let data = slice.get_mapped_range();
        let overflow = u32::from_ne_bytes(data[readback_size..readback_size + 4].try_into().unwrap());
        let read: &[GpuBody] = bytemuck::cast_slice(&data[..readback_size]);
        if read.iter().any(|body| {
            body.position.iter().chain(body.rotation.iter()).chain(body.velocity.iter())
                .chain(body.angular_velocity.iter()).chain(body.extents_mass.iter())
                .any(|value| !value.is_finite())
        }) {
            drop(data);
            readback.unmap();
            return Err(format!("Rigid GPU state lost finite precision at frame {frame}; reduce mass/velocity/scale extremes"));
        }
        current_state.copy_from_slice(read);
        frames.push(state_frame(read));
        drop(data);
        readback.unmap();
        if overflow != 0 {
            return Err("Rigid spatial hash contact capacity exceeded (128 neighbors in one local cell neighborhood); reduce clustering or scale up the scene".into());
        }
    }
    Ok(RigidOutput { adapter: info.name, frames })
}
