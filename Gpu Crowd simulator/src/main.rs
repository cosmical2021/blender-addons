use bytemuck::{Pod, Zeroable};
use serde::{Deserialize, Serialize};
use std::{env, fs, sync::mpsc};
use wgpu::util::DeviceExt;

mod navigation;
mod switching;
mod collision;
mod rigid;

#[derive(Deserialize)]
struct Input {
    points: Vec<[f32; 2]>,
    #[serde(default)]
    routes: Vec<Route>,
    #[serde(default)]
    switch_groups: Vec<SwitchGroup>,
    agents: Vec<InitialAgent>,
    #[serde(default)]
    obstacles: Vec<Vec<[f32; 4]>>,
    #[serde(default)]
    hits: Vec<Vec<[f32; 4]>>,
    #[serde(default)]
    mesh_obstacles: Vec<Vec<collision::Mesh>>,
    #[serde(default)]
    mesh_hits: Vec<Vec<collision::Mesh>>,
    #[serde(default = "default_body_height")]
    body_height: f32,
    frames: u32,
    dt: f32,
    speed: f32,
    acceleration: f32,
    radius: f32,
    separation: f32,
    #[serde(default)]
    cohesion: f32,
    #[serde(default)]
    alignment: f32,
    #[serde(default = "default_neighbor_radius")]
    neighbor_radius: f32,
    #[serde(default)]
    attractor: Option<Field>,
    #[serde(default)]
    repeller: Option<Field>,
    #[serde(default)]
    explosions: Vec<Explosion>,
    #[serde(default)]
    scatter: Vec<[f32; 4]>,
    #[serde(default)]
    scatter_probability: f32,
    #[serde(default)]
    seed: u32,
    #[serde(default = "default_gravity")]
    gravity: f32,
    #[serde(default)]
    grid_routing: bool,
    #[serde(default = "default_grid_cell")]
    grid_cell: f32,
    #[serde(default = "default_grid_margin")]
    grid_margin: f32,
    #[serde(default = "default_grid_limit")]
    grid_limit: usize,
    #[serde(default)]
    terrain: Option<Terrain>,
    #[serde(default = "default_slope_cost")]
    slope_cost: f32,
    #[serde(default)]
    slope_slow: f32,
    cyclic: bool,
}

fn default_neighbor_radius() -> f32 { 2.0 }
fn default_gravity() -> f32 { 9.81 }
fn default_grid_cell() -> f32 { 0.4 }
fn default_grid_margin() -> f32 { 4.0 }
fn default_grid_limit() -> usize { 150_000 }
fn default_slope_cost() -> f32 { 4.0 }
fn default_body_height() -> f32 { 1.8 }

#[derive(Deserialize)]
struct Terrain {
    origin: [f32; 2],
    cell: f32,
    width: usize,
    height: usize,
    weights: Vec<f32>,
    heights: Vec<f32>,
    max_gradient: f32,
}

#[derive(Deserialize)]
struct Field {
    position: [f32; 2],
    radius: f32,
    strength: f32,
    power: f32,
}

#[derive(Deserialize)]
struct Explosion {
    frame: u32,
    position: [f32; 2],
    radius: f32,
    strength: f32,
    speed: f32,
    upward: f32,
    falloff: f32,
    #[serde(default)]
    fracture: bool,
}

#[derive(Deserialize)]
struct InitialAgent {
    position: [f32; 2],
    #[serde(default)]
    ground: f32,
    lateral: f32,
    #[serde(default)]
    route: usize,
    #[serde(default)]
    switch_group: Option<usize>,
}

#[derive(Deserialize)]
struct SwitchGroup {
    routes: Vec<usize>,
    nearest_paths: usize,
    radius: f32,
    interval_frames: u32,
}

#[derive(Deserialize)]
struct Route {
    points: Vec<[f32; 2]>,
    cyclic: bool,
}

#[repr(C)]
#[derive(Clone, Copy, Pod, Zeroable)]
struct Agent {
    position: [f32; 4],
    velocity: [f32; 4],
    meta: [f32; 4],
    join: [f32; 4],
    body: [f32; 4],
}

#[repr(C)]
#[derive(Clone, Copy, Pod, Zeroable)]
struct Params {
    count: u32,
    blasts: u32,
    cyclic: u32,
    obstacles: u32,
    dt: f32,
    speed: f32,
    acceleration: f32,
    radius: f32,
    separation: f32,
    hits: u32,
    cohesion: f32,
    alignment: f32,
    neighbor_radius: f32,
    _padding: [f32; 3],
    attractor: [f32; 4],
    repeller: [f32; 4],
    attract_power: f32,
    repel_power: f32,
    gravity: f32,
    slope_slow: f32,
    scatter: [f32; 4],
    scatter_enabled: u32,
    scatter_probability: f32,
    seed: u32,
    grid_enabled: u32,
    terrain_grid: [f32; 4],
    terrain_size: [u32; 4],
    mesh_counts: [u32; 4],
    body_size: [f32; 4],
}

#[derive(Serialize)]
struct Output {
    adapter: String,
    frames: Vec<Vec<[f32; 6]>>,
    fractures: Vec<Option<[u32; 2]>>,
}

fn validate(input: &Input) -> Result<(), String> {
    collision::validate(&input.mesh_obstacles, input.frames)?;
    collision::validate(&input.mesh_hits, input.frames)?;
    if !input.body_height.is_finite() || input.body_height <= 0.0
        || input.agents.iter().any(|a| !a.ground.is_finite()) {
        return Err("Collision body height must be positive and ground height finite".into());
    }
    if !(2..=128).contains(&input.points.len())
        || input.routes.len() > 127
        || input.agents.is_empty()
        || input.agents.len() > 2000
        || input.frames == 0
        || input.frames > 2000
        || input.agents.len() * input.frames as usize > 1_000_000
    {
        return Err("Limits: 2-128 path points, 1-2000 agents, 1-2000 frames and at most 1,000,000 agent-frames".into());
    }
    let values = [input.dt, input.speed, input.acceleration, input.radius, input.separation,
        input.cohesion, input.alignment, input.neighbor_radius];
    if values.iter().any(|v| !v.is_finite())
        || input.dt <= 0.0 || input.dt > 1.0 || input.speed <= 0.0
        || input.acceleration <= 0.0 || input.radius <= 0.0 || input.separation < 0.0
        || input.cohesion < 0.0 || input.alignment < 0.0 || input.neighbor_radius <= 0.0
        || input.points.iter().flatten().any(|x| !x.is_finite())
        || input.agents.iter().any(|a| a.position.iter().any(|x| !x.is_finite()) || !a.lateral.is_finite())
    {
        return Err("Simulation parameters must be finite and positive (separation can be zero)".into());
    }
    for (name, snapshots) in [("Obstacle", &input.obstacles), ("Hit", &input.hits)] {
        if !snapshots.is_empty() && snapshots.len() != input.frames as usize {
            return Err(format!("{name} snapshots must be empty or contain one entry per frame"));
        }
        if snapshots.iter().any(|frame| frame.len() > 128 || frame.iter().any(|b|
            b.iter().any(|v| !v.is_finite()) || b[0] > b[2] || b[1] > b[3]))
        {
            return Err(format!("{name} snapshots require at most 128 finite XY bounding boxes per frame"));
        }
    }
    for field in [&input.attractor, &input.repeller].into_iter().flatten() {
        if field.position.iter().any(|v| !v.is_finite())
            || [field.radius, field.strength, field.power].iter().any(|v| !v.is_finite())
            || field.radius <= 0.0 || field.strength < 0.0 || field.power <= 0.0 {
            return Err("Field radius and power must be positive and strength nonnegative".into());
        }
    }
    if (!input.scatter.is_empty() && input.scatter.len() != input.frames as usize)
        || input.scatter.iter().any(|b| b.iter().any(|v| !v.is_finite()) || b[0] > b[2] || b[1] > b[3])
        || !input.scatter_probability.is_finite() || !(0.0..=1.0).contains(&input.scatter_probability) {
        return Err("Scatter requires one finite XY box per frame and a probability between 0 and 1".into());
    }
    if !input.gravity.is_finite() || input.gravity <= 0.0 || input.explosions.len() > 128 {
        return Err("Gravity must be positive; at most 128 explosions are supported".into());
    }
    for blast in &input.explosions {
        if blast.frame >= input.frames || blast.position.iter().any(|v| !v.is_finite())
            || [blast.radius, blast.strength, blast.speed, blast.upward, blast.falloff]
                .iter().any(|v| !v.is_finite())
            || blast.radius <= 0.0 || blast.strength < 0.0 || blast.speed < 0.0
            || blast.upward < 0.0 || blast.falloff < 0.0 {
            return Err("Invalid explosion frame, radius, strength, speed, upward speed or falloff".into());
        }
    }
    if input.grid_routing && (!input.grid_cell.is_finite() || input.grid_cell < 0.05
        || !input.grid_margin.is_finite() || input.grid_margin < 0.1
        || !(100..=500_000).contains(&input.grid_limit)) {
        return Err("Grid cell must be at least 0.05, margin at least 0.1, and cell limit 100-500000".into());
    }
    if let Some(terrain) = &input.terrain {
        let count = terrain.width.checked_mul(terrain.height);
        if !input.grid_routing || !input.slope_cost.is_finite() || !(0.0..=100.0).contains(&input.slope_cost)
            || !input.slope_slow.is_finite() || !(0.0..=0.99).contains(&input.slope_slow)
            || terrain.origin.iter().any(|v| !v.is_finite()) || !terrain.cell.is_finite()
            || terrain.cell != input.grid_cell || terrain.width == 0 || terrain.height == 0
            || count != Some(terrain.weights.len()) || terrain.weights.len() > input.grid_limit
            || terrain.weights.iter().any(|v| !v.is_finite() || !(-1.0..=1.0).contains(v))
            || terrain.heights.len() != terrain.weights.len()
            || terrain.heights.iter().any(|v| !v.is_finite())
            || !terrain.max_gradient.is_finite() || terrain.max_gradient <= 0.0
            || input.speed * input.dt > terrain.cell * 64.0 {
            return Err("Invalid terrain grid, slope cost, or speed: terrain checks allow at most 64 cells per frame".into());
        }
    }
    if input.agents.iter().any(|a| a.route > input.routes.len()) {
        return Err("Agent references a missing path".into());
    }
    if input.switch_groups.len() > 32 || (!input.switch_groups.is_empty() && !input.grid_routing) {
        return Err("Nearby path switching requires grid routing and at most 32 switching groups".into());
    }
    for group in &input.switch_groups {
        let unique: std::collections::HashSet<_> = group.routes.iter().collect();
        if !(2..=32).contains(&group.routes.len()) || unique.len() != group.routes.len()
            || group.routes.iter().any(|route| *route > input.routes.len())
            || !(1..=32).contains(&group.nearest_paths)
            || !group.radius.is_finite() || group.radius <= 0.0 || group.interval_frames == 0 {
            return Err("Invalid nearby path switching group".into());
        }
    }
    if input.agents.iter().any(|agent| agent.switch_group.map_or(false, |index|
        input.switch_groups.get(index).map_or(true, |group| !group.routes.contains(&agent.route)))) {
        return Err("Agent references a missing switching group or path outside its group".into());
    }
    let paths = std::iter::once((&input.points, input.cyclic))
        .chain(input.routes.iter().map(|route| (&route.points, route.cyclic)));
    let mut total_points = 0;
    for (points, cyclic) in paths {
        if !(2..=128).contains(&points.len()) || points.iter().flatten().any(|x| !x.is_finite()) {
            return Err("Each path requires 2-128 finite XY points".into());
        }
        total_points += points.len();
        if total_points > 1024 {
            return Err("All paths together are limited to 1024 points".into());
        }
        let segment_count = if cyclic { points.len() } else { points.len() - 1 };
        for i in 0..segment_count {
            let a = points[i];
            let b = points[(i + 1) % points.len()];
            if (a[0] - b[0]).hypot(a[1] - b[1]) < 0.0001 {
                return Err("Path contains consecutive points with identical XY positions".into());
            }
        }
    }
    Ok(())
}

async fn run(input: Input) -> Result<Output, String> {
    validate(&input)?;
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
    let mesh_capacity = (input.mesh_obstacles.iter().map(|m| collision::packed_words(m)).max().unwrap_or(0)
        + input.mesh_hits.iter().map(|m| collision::packed_words(m)).max().unwrap_or(0)).max(1);
    let path_capacity = 1024 + mesh_capacity;
    let (device, queue) = adapter.request_device(&wgpu::DeviceDescriptor {
        label: Some("Crowd GPU engine"),
        required_features: wgpu::Features::empty(),
        required_limits: collision::storage_limits(&adapter, (path_capacity * 16) as u64)?,
    }, None).await.map_err(|e| format!("Could not open GPU: {e}"))?;

    let mut paths = Vec::new();
    let mut path_info = Vec::new();
    for (points, cyclic) in std::iter::once((&input.points, input.cyclic))
        .chain(input.routes.iter().map(|route| (&route.points, route.cyclic))) {
        path_info.push((paths.len() as f32, points.len() as f32, cyclic as u32 as f32));
        paths.extend(points.iter().map(|p| [p[0], p[1], 0.0, 0.0]));
    }
    let mut fractures = vec![None; input.agents.len()];
    let initial_hits: Vec<_> = collision::frame(&input.mesh_hits, 0).iter().cloned()
        .map(collision::PreparedMesh::new).collect();
    let agents: Vec<Agent> = input.agents.iter().enumerate().map(|(index, a)| {
        let mut agent = Agent {
        position: [a.position[0], a.position[1], path_info[a.route].0, path_info[a.route].1],
        velocity: [0.0; 4],
        meta: [1.0, a.lateral, if input.hits.first().map_or(false, |boxes| boxes.iter().any(|b| {
            a.position[0] >= b[0] - input.radius && a.position[0] <= b[2] + input.radius &&
            a.position[1] >= b[1] - input.radius && a.position[1] <= b[3] + input.radius
        })) { 1.0 } else { 0.0 }, path_info[a.route].2],
        join: [0.0, 0.0, 0.0, a.switch_group.map_or(0.0, |index| (index + 1) as f32)],
        body: [a.ground, 0.0, 0.0, 0.0],
        };
        if initial_hits.iter().any(|mesh| mesh.occupied(a.position, a.ground, input.body_height, input.radius)) {
            agent.meta[2] = 1.0;
        }
        for (blast_index, blast) in input.explosions.iter().enumerate().filter(|(_, blast)| blast.frame == 0) {
            let dx = a.position[0] - blast.position[0];
            let dy = a.position[1] - blast.position[1];
            let distance = dx.hypot(dy);
            if distance <= blast.radius {
                if agent.meta[2] < 0.5 && blast.fracture {
                    fractures[index] = Some([0, blast_index as u32]);
                }
                let angle = index as f32 * 2.399_963;
                let direction = if distance > 0.00001 { [dx / distance, dy / distance] }
                    else { [angle.cos(), angle.sin()] };
                let scale = blast.strength * (1.0 - distance / blast.radius).powf(blast.falloff);
                agent.meta[2] = 1.0;
                agent.velocity[0] += direction[0] * blast.speed * scale;
                agent.velocity[1] += direction[1] * blast.speed * scale;
                agent.velocity[2] += blast.upward * scale;
            }
        }
        agent
    }).collect();
    let mut router = if input.grid_routing {
        Some(navigation::GridRouter::new(&input, &paths)?)
    } else {
        None
    };
    let mut current_agents = agents.clone();
    let mut active_routes: Vec<usize> = input.agents.iter().map(|agent| agent.route).collect();
    let terrain_data: Vec<[f32; 4]> = input.terrain.as_ref().map_or_else(Vec::new, |terrain| {
        terrain.weights.chunks(4).chain(terrain.heights.chunks(4)).map(|values| {
            let mut packed = [-1.0; 4];
            packed[..values.len()].copy_from_slice(values);
            packed
        }).collect()
    });
    let field_data = |field: &Option<Field>| field.as_ref()
        .map_or([0.0; 4], |f| [f.position[0], f.position[1], f.radius, f.strength]);
    let mut params = Params {
        count: agents.len() as u32, blasts: 0, cyclic: 0,
        obstacles: 0, dt: input.dt, speed: input.speed, acceleration: input.acceleration,
        radius: input.radius, separation: input.separation, hits: 0,
        cohesion: input.cohesion, alignment: input.alignment, neighbor_radius: input.neighbor_radius,
        _padding: [0.0; 3],
        attractor: field_data(&input.attractor), repeller: field_data(&input.repeller),
        attract_power: input.attractor.as_ref().map_or(1.0, |f| f.power),
        repel_power: input.repeller.as_ref().map_or(1.0, |f| f.power),
        gravity: input.gravity, slope_slow: input.slope_slow,
        scatter: [0.0; 4], scatter_enabled: 0, scatter_probability: input.scatter_probability,
        seed: input.seed, grid_enabled: input.grid_routing as u32,
        terrain_grid: input.terrain.as_ref().map_or([0.0; 4],
            |t| [t.origin[0], t.origin[1], t.cell, t.max_gradient]),
        terrain_size: input.terrain.as_ref().map_or([0; 4],
            |t| [t.width as u32, t.height as u32, 1, 0]),
        mesh_counts: [0; 4],
        body_size: [input.body_height, 0.0, 0.0, 0.0],
    };
    let buffer = |label, contents: &[u8], usage| device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
        label: Some(label), contents, usage,
    });
    let usage = wgpu::BufferUsages::STORAGE | wgpu::BufferUsages::COPY_SRC | wgpu::BufferUsages::COPY_DST;
    let a = buffer("agents A", bytemuck::cast_slice(&agents), usage);
    let b = buffer("agents B", bytemuck::cast_slice(&agents), usage);
    let path = device.create_buffer(&wgpu::BufferDescriptor {
        label: Some("path and mesh BVHs"), size: (path_capacity * 16) as u64,
        usage: wgpu::BufferUsages::STORAGE | wgpu::BufferUsages::COPY_DST, mapped_at_creation: false,
    });
    queue.write_buffer(&path, 0, bytemuck::cast_slice(&paths));
    let parameters = buffer("parameters", bytemuck::bytes_of(&params),
        wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST);
    let obstacle_capacity = (input.obstacles.iter().map(Vec::len).max().unwrap_or(0)
        + input.hits.iter().map(Vec::len).max().unwrap_or(0) + input.explosions.len() * 2
        + if input.grid_routing { agents.len() } else { 0 } + terrain_data.len()).max(1);
    let obstacles = device.create_buffer(&wgpu::BufferDescriptor {
        label: Some("obstacles"),
        size: (obstacle_capacity * std::mem::size_of::<[f32; 4]>()) as u64,
        usage: wgpu::BufferUsages::STORAGE | wgpu::BufferUsages::COPY_DST,
        mapped_at_creation: false,
    });
    let size = (agents.len() * std::mem::size_of::<Agent>()) as u64;
    let readback = device.create_buffer(&wgpu::BufferDescriptor {
        label: Some("readback"), size, usage: wgpu::BufferUsages::MAP_READ | wgpu::BufferUsages::COPY_DST,
        mapped_at_creation: false,
    });
    let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
        label: Some("crowd steering"), source: wgpu::ShaderSource::Wgsl(include_str!("steering.wgsl").into()),
    });
    let pipeline = device.create_compute_pipeline(&wgpu::ComputePipelineDescriptor {
        label: Some("crowd simulation"), layout: None, module: &shader, entry_point: "main",
    });
    let layout = pipeline.get_bind_group_layout(0);
    let bind = |src: &wgpu::Buffer, dst: &wgpu::Buffer| device.create_bind_group(&wgpu::BindGroupDescriptor {
        label: None, layout: &layout,
        entries: &[
            wgpu::BindGroupEntry { binding: 0, resource: src.as_entire_binding() },
            wgpu::BindGroupEntry { binding: 1, resource: dst.as_entire_binding() },
            wgpu::BindGroupEntry { binding: 2, resource: path.as_entire_binding() },
            wgpu::BindGroupEntry { binding: 3, resource: parameters.as_entire_binding() },
            wgpu::BindGroupEntry { binding: 4, resource: obstacles.as_entire_binding() },
        ],
    });
    let bindings = [bind(&a, &b), bind(&b, &a)];
    let mut frames = Vec::with_capacity(input.frames as usize);
    frames.push(agents.iter().map(|a| [a.position[0], a.position[1], a.velocity[0], a.velocity[1],
        a.meta[2], a.velocity[3]]).collect());
    for frame in 1..input.frames {
        let obstacle_frame = input.obstacles.get(frame as usize).map(Vec::as_slice).unwrap_or(&[]);
        let mesh_obstacles = collision::frame(&input.mesh_obstacles, frame);
        let mesh_hits = collision::frame(&input.mesh_hits, frame);
        params.mesh_counts = [mesh_obstacles.len() as u32, mesh_hits.len() as u32, paths.len() as u32, 0];
        if frame == 1 || input.mesh_obstacles.len() > 1 || input.mesh_hits.len() > 1 {
            queue.write_buffer(&path, (paths.len() * 16) as u64,
                bytemuck::cast_slice(&collision::pack(mesh_obstacles, mesh_hits)));
        }
        if let Some(router) = router.as_mut() { router.set_meshes(mesh_obstacles); }
        if !input.switch_groups.is_empty() {
            let router = router.as_mut().ok_or("Nearby path switching requires grid routing")?;
            let changed = switching::update(
                &input, &paths, &path_info, &mut current_agents, &mut active_routes,
                router, obstacle_frame, frame);
            if changed {
                let source = if frame % 2 == 1 { &a } else { &b };
                queue.write_buffer(source, 0, bytemuck::cast_slice(&current_agents));
            }
        }
        if !input.obstacles.is_empty() || !input.hits.is_empty() || !input.explosions.is_empty()
            || !input.scatter.is_empty() || input.grid_routing
            || !input.mesh_obstacles.is_empty() || !input.mesh_hits.is_empty() {
            let hit_frame = input.hits.get(frame as usize).map(Vec::as_slice).unwrap_or(&[]);
            params.obstacles = obstacle_frame.len() as u32;
            params.hits = hit_frame.len() as u32;
            if let Some(scatter) = input.scatter.get(frame as usize) {
                params.scatter = *scatter;
                params.scatter_enabled = 1;
            }
            let mut boxes: Vec<_> = obstacle_frame.iter().chain(hit_frame).copied().collect();
            params.blasts = 0;
            for blast in input.explosions.iter().filter(|blast| blast.frame == frame) {
                boxes.push([blast.position[0], blast.position[1], blast.radius, blast.strength]);
                boxes.push([blast.speed, blast.upward, blast.falloff, 0.0]);
                params.blasts += 1;
            }
            if let Some(router) = router.as_mut() {
                boxes.extend(router.waypoints(obstacle_frame, &current_agents, &paths, &input));
            }
            boxes.extend_from_slice(&terrain_data);
            if !boxes.is_empty() {
                queue.write_buffer(&obstacles, 0, bytemuck::cast_slice(&boxes));
            }
            queue.write_buffer(&parameters, 0, bytemuck::bytes_of(&params));
        }
        let mut encoder = device.create_command_encoder(&wgpu::CommandEncoderDescriptor { label: None });
        {
            let mut pass = encoder.begin_compute_pass(&wgpu::ComputePassDescriptor { label: None, timestamp_writes: None });
            pass.set_pipeline(&pipeline);
            pass.set_bind_group(0, &bindings[((frame - 1) % 2) as usize], &[]);
            pass.dispatch_workgroups((params.count + 63) / 64, 1, 1);
        }
        let result = if frame % 2 == 1 { &b } else { &a };
        encoder.copy_buffer_to_buffer(result, 0, &readback, 0, size);
        queue.submit(Some(encoder.finish()));
        let slice = readback.slice(..);
        let (sender, receiver) = mpsc::channel();
        slice.map_async(wgpu::MapMode::Read, move |result| { let _ = sender.send(result); });
        device.poll(wgpu::Maintain::Wait);
        receiver.recv().map_err(|e| format!("GPU readback failed: {e}"))?
            .map_err(|e| format!("GPU readback failed: {e}"))?;
        let data = slice.get_mapped_range();
        let result_agents = bytemuck::cast_slice::<u8, Agent>(&data);
        for (index, previous) in current_agents.iter().enumerate() {
            if previous.meta[2] < 0.5 && result_agents[index].meta[2] > 0.5 {
                if let Some((blast_index, blast)) = input.explosions.iter().enumerate().find(|(_, blast)|
                    blast.frame == frame && (previous.position[0] - blast.position[0])
                        .hypot(previous.position[1] - blast.position[1]) <= blast.radius) {
                    if blast.fracture { fractures[index] = Some([frame, blast_index as u32]); }
                }
            }
        }
        current_agents.copy_from_slice(result_agents);
        frames.push(result_agents.iter()
            .map(|a| [a.position[0], a.position[1], a.velocity[0], a.velocity[1], a.meta[2],
                a.velocity[3]]).collect());
        drop(data);
        readback.unmap();
    }
    Ok(Output { adapter: format!("{} ({:?})", info.name, info.backend), frames, fractures })
}

fn main() {
    if let Err(error) = execute() {
        eprintln!("{error}");
        std::process::exit(1);
    }
}

fn execute() -> Result<(), String> {
    let args: Vec<_> = env::args_os().collect();
    if args.len() == 4 && args[1] == "--rigid" {
        let bytes = fs::read(&args[2]).map_err(|e| format!("Cannot read rigid input: {e}"))?;
        let input: rigid::RigidInput = serde_json::from_slice(&bytes)
            .map_err(|e| format!("Invalid rigid input: {e}"))?;
        let output = pollster::block_on(rigid::run(input))?;
        let bytes = serde_json::to_vec(&output).map_err(|e| format!("Cannot serialize rigid output: {e}"))?;
        fs::write(&args[3], bytes).map_err(|e| format!("Cannot write rigid output: {e}"))?;
        return Ok(());
    }
    let grid_spec = args.len() == 4 && args[1] == "--grid-spec";
    if args.len() != 3 && !grid_spec {
        return Err("Usage: crowd-gpu-engine [--grid-spec] INPUT.json OUTPUT.json".into());
    }
    let input_index = if grid_spec { 2 } else { 1 };
    let input = fs::read(&args[input_index]).map_err(|e| format!("Cannot read input: {e}"))?;
    let input: Input = serde_json::from_slice(&input).map_err(|e| format!("Invalid input: {e}"))?;
    let bytes = if grid_spec {
        validate(&input)?;
        if !input.grid_routing {
            return Err("Grid routing must be enabled to request a grid specification".into());
        }
        let paths: Vec<[f32; 4]> = std::iter::once(&input.points)
            .chain(input.routes.iter().map(|route| &route.points))
            .flat_map(|points| points.iter().map(|p| [p[0], p[1], 0.0, 0.0])).collect();
        let spec = navigation::GridRouter::new(&input, &paths)?.spec();
        serde_json::to_vec(&spec)
    } else {
        serde_json::to_vec(&pollster::block_on(run(input))?)
    }.map_err(|e| format!("Cannot serialize output: {e}"))?;
    fs::write(&args[input_index + 1], bytes).map_err(|e| format!("Cannot write output: {e}"))?;
    Ok(())
}
