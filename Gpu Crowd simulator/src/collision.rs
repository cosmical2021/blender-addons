use serde::Deserialize;

pub(crate) const GEOMETRY_LIMIT: usize = 1_000_000;

#[derive(Clone, PartialEq, Deserialize)]
pub(crate) struct Mesh {
    pub triangles: Vec<[[f32; 3]; 3]>,
    #[serde(default)]
    pub closed: bool,
    #[serde(default)]
    pub vertex_count: usize,
}

pub(crate) fn validate(frames: &[Vec<Mesh>], count: u32) -> Result<(), String> {
    if !frames.is_empty() && frames.len() != 1 && frames.len() != count as usize {
        return Err("Mesh collision snapshots need one static entry or one entry per frame".into());
    }
    if frames.iter().any(|meshes| meshes.len() > 128
        || meshes.iter().map(|m| m.triangles.len()).sum::<usize>() > GEOMETRY_LIMIT
        || meshes.iter().map(|m| m.vertex_count).sum::<usize>() > GEOMETRY_LIMIT
        || meshes.iter().any(|mesh| mesh.triangles.is_empty()
            || mesh.triangles.iter().flatten().flatten().any(|v| !v.is_finite()))) {
        return Err("Mesh collisions require nonempty finite meshes, at most 128 meshes, 1,000,000 vertices and 1,000,000 triangles per collection per frame".into());
    }
    Ok(())
}

pub(crate) fn frame<T>(frames: &[Vec<T>], index: u32) -> &[T] {
    frames.get(if frames.len() == 1 { 0 } else { index as usize })
        .map(Vec::as_slice).unwrap_or(&[])
}

#[derive(Clone, Copy, Default)]
pub(crate) struct BvhNode {
    pub min: [f32; 3],
    pub max: [f32; 3],
    pub left: i32,
    pub right: i32,
}

pub(crate) fn triangle_bounds(points: &[[f32; 3]; 3]) -> ([f32; 3], [f32; 3], [f32; 3]) {
    let mut low = [f32::INFINITY; 3];
    let mut high = [f32::NEG_INFINITY; 3];
    let mut center = [0.0; 3];
    for point in points {
        for axis in 0..3 {
            low[axis] = low[axis].min(point[axis]);
            high[axis] = high[axis].max(point[axis]);
            center[axis] += point[axis] / 3.0;
        }
    }
    (low, high, center)
}

pub(crate) fn build_bvh(bounds: impl Iterator<Item = ([f32; 3], [f32; 3], [f32; 3])>) -> Vec<BvhNode> {
    let bounds: Vec<_> = bounds.collect();
    if bounds.is_empty() { return Vec::new(); }
    let mut order: Vec<usize> = (0..bounds.len()).collect();
    let mut nodes = Vec::with_capacity(bounds.len() * 2);
    fn rec(order: &mut [usize], bounds: &[([f32; 3], [f32; 3], [f32; 3])], nodes: &mut Vec<BvhNode>) -> i32 {
        let index = nodes.len() as i32;
        nodes.push(BvhNode::default());
        let mut min = [f32::INFINITY; 3];
        let mut max = [f32::NEG_INFINITY; 3];
        for &tri in order.iter() {
            for axis in 0..3 {
                min[axis] = min[axis].min(bounds[tri].0[axis]);
                max[axis] = max[axis].max(bounds[tri].1[axis]);
            }
        }
        if order.len() == 1 {
            nodes[index as usize] = BvhNode { min, max, left: -(order[0] as i32) - 1, right: -1 };
        } else {
            let axis = (0..3).max_by(|&a, &b| (max[a] - min[a]).total_cmp(&(max[b] - min[b]))).unwrap_or(0);
            let middle = order.len() / 2;
            order.select_nth_unstable_by(middle, |&a, &b|
                bounds[a].2[axis].total_cmp(&bounds[b].2[axis]).then(a.cmp(&b)));
            let (left_slice, right_slice) = order.split_at_mut(middle);
            let left = rec(left_slice, bounds, nodes);
            let right = rec(right_slice, bounds, nodes);
            nodes[index as usize] = BvhNode { min, max, left, right };
        }
        index
    }
    rec(&mut order, &bounds, &mut nodes);
    nodes
}

pub(crate) fn storage_limits(adapter: &wgpu::Adapter, bytes: u64) -> Result<wgpu::Limits, String> {
    let available = adapter.limits();
    if bytes > available.max_buffer_size || bytes > available.max_storage_buffer_binding_size as u64 {
        return Err(format!("Collision geometry needs a {bytes}-byte GPU storage buffer; this GPU supports at most {} bytes per binding and {} bytes per buffer. Reduce collider geometry or use a GPU with higher limits",
            available.max_storage_buffer_binding_size, available.max_buffer_size));
    }
    let mut required = wgpu::Limits::downlevel_defaults();
    required.max_buffer_size = required.max_buffer_size.max(bytes);
    required.max_storage_buffer_binding_size = required.max_storage_buffer_binding_size.max(bytes as u32);
    Ok(required)
}

pub(crate) fn packed_words(meshes: &[Mesh]) -> usize {
    meshes.len() * 3 + meshes.iter().map(|m| m.triangles.len() * 7 - 2).sum::<usize>()
}

pub(crate) fn pack(obstacles: &[Mesh], hits: &[Mesh]) -> Vec<[f32; 4]> {
    let mut result = Vec::with_capacity((packed_words(obstacles) + packed_words(hits)).max(1));
    result.resize((obstacles.len() + hits.len()) * 3, [0.0; 4]);
    for (index, mesh) in obstacles.iter().chain(hits).enumerate() {
        let nodes = build_bvh(mesh.triangles.iter().map(triangle_bounds));
        let root = nodes[0];
        result[index * 3] = [root.min[0], root.min[1], root.min[2], result.len() as f32];
        result[index * 3 + 1] = [root.max[0], root.max[1], root.max[2], mesh.triangles.len() as f32];
        result.extend(mesh.triangles.iter().flatten().map(|v| [v[0], v[1], v[2], 0.0]));
        result[index * 3 + 2] = [mesh.closed as u32 as f32, result.len() as f32, nodes.len() as f32, 0.0];
        for node in nodes {
            result.push([node.min[0], node.min[1], node.min[2], node.left as f32]);
            result.push([node.max[0], node.max[1], node.max[2], node.right as f32]);
        }
    }
    if result.is_empty() { result.push([0.0; 4]); }
    result
}

pub(crate) fn clipped(triangle: &[[f32; 3]; 3], bottom: f32, top: f32) -> Vec<[f32; 2]> {
    let mut polygon = triangle.to_vec();
    for (height, above) in [(bottom, true), (top, false)] {
        let mut output = Vec::new();
        if polygon.is_empty() { return Vec::new(); }
        let mut previous = *polygon.last().unwrap();
        for current in &polygon {
            let a = if above { previous[2] >= height } else { previous[2] <= height };
            let b = if above { current[2] >= height } else { current[2] <= height };
            if a != b {
                let t = (height - previous[2]) / (current[2] - previous[2]);
                output.push([previous[0] + t * (current[0] - previous[0]),
                             previous[1] + t * (current[1] - previous[1]), height]);
            }
            if b { output.push(*current); }
            previous = *current;
        }
        polygon = output;
    }
    polygon.iter().map(|v| [v[0], v[1]]).collect()
}

fn cross(a: [f32; 2], b: [f32; 2]) -> f32 { a[0] * b[1] - a[1] * b[0] }
fn sub(a: [f32; 2], b: [f32; 2]) -> [f32; 2] { [a[0] - b[0], a[1] - b[1]] }

pub(crate) fn contains(mesh: &Mesh, p: [f32; 3]) -> bool {
    if !mesh.closed { return false; }
    let mut angle = 0.0_f64;
    for triangle in &mesh.triangles {
        let vertices = triangle.map(|v| [v[0] as f64 - p[0] as f64,
            v[1] as f64 - p[1] as f64, v[2] as f64 - p[2] as f64]);
        let [a, b, c] = vertices;
        let dot = |u: [f64; 3], v: [f64; 3]| u[0] * v[0] + u[1] * v[1] + u[2] * v[2];
        let lengths = vertices.map(|v| dot(v, v).sqrt());
        let determinant = a[0] * (b[1] * c[2] - b[2] * c[1])
            + a[1] * (b[2] * c[0] - b[0] * c[2])
            + a[2] * (b[0] * c[1] - b[1] * c[0]);
        let denominator = lengths[0] * lengths[1] * lengths[2]
            + dot(a, b) * lengths[2] + dot(b, c) * lengths[0] + dot(c, a) * lengths[1];
        angle += 2.0 * determinant.atan2(denominator);
    }
    angle.abs() > std::f64::consts::TAU
}

pub(crate) struct PreparedMesh {
    pub mesh: Mesh,
    pub nodes: Vec<BvhNode>,
}

impl PreparedMesh {
    pub(crate) fn new(mesh: Mesh) -> Self {
        let nodes = build_bvh(mesh.triangles.iter().map(triangle_bounds));
        Self { mesh, nodes }
    }

    pub(crate) fn occupied(&self, p: [f32; 2], bottom: f32, height: f32, radius: f32) -> bool {
        let low = [p[0] - radius, p[1] - radius, bottom];
        let high = [p[0] + radius, p[1] + radius, bottom + height];
        let root = self.nodes[0];
        if (0..3).any(|a| low[a] > root.max[a] || high[a] < root.min[a]) { return false; }
        if self.mesh.closed && self.contains([p[0], p[1], bottom + height * 0.5]) { return true; }
        let mut stack = vec![0usize];
        while let Some(index) = stack.pop() {
            let node = self.nodes[index];
            if (0..3).any(|a| low[a] > node.max[a] || high[a] < node.min[a]) { continue; }
            if node.left < 0 {
                if triangle_occupied(&self.mesh.triangles[(-node.left - 1) as usize], p, bottom, height, radius) {
                    return true;
                }
            } else {
                stack.push(node.right as usize);
                stack.push(node.left as usize);
            }
        }
        false
    }

    fn contains(&self, p: [f32; 3]) -> bool {
        if self.mesh.triangles.len() <= 8192 { return contains(&self.mesh, p); }
        let direction = [1.0_f64, 0.37139068, 0.69474659];
        let cross = |a: [f64; 3], b: [f64; 3]| [
            a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
        let dot = |a: [f64; 3], b: [f64; 3]| a.iter().zip(b).map(|(a, b)| a * b).sum::<f64>();
        let mut winding = 0i32;
        let mut stack = vec![0usize];
        while let Some(index) = stack.pop() {
            let node = self.nodes[index];
            let near = (0..3).map(|a| (node.min[a] as f64 - p[a] as f64) / direction[a]).fold(0.0_f64, f64::max);
            let far = (0..3).map(|a| (node.max[a] as f64 - p[a] as f64) / direction[a]).fold(f64::INFINITY, f64::min);
            if near > far { continue; }
            if node.left >= 0 {
                stack.push(node.right as usize);
                stack.push(node.left as usize);
                continue;
            }
            let t = self.mesh.triangles[(-node.left - 1) as usize];
            let edge = |a: [f32; 3], b: [f32; 3]| std::array::from_fn(|i| a[i] as f64 - b[i] as f64);
            let e1 = edge(t[1], t[0]);
            let e2 = edge(t[2], t[0]);
            let h = cross(direction, e2);
            let det = dot(e1, h);
            if det.abs() < 1e-20 { continue; }
            let s = edge(p, t[0]);
            let u = dot(s, h) / det;
            let q = cross(s, e1);
            let v = dot(direction, q) / det;
            if u >= 0.0 && v >= 0.0 && u + v <= 1.0 && dot(e2, q) / det > 1e-9 {
                winding += if det > 0.0 { 1 } else { -1 };
            }
        }
        winding != 0
    }
}

fn triangle_occupied(triangle: &[[f32; 3]; 3], p: [f32; 2], bottom: f32, height: f32, radius: f32) -> bool {
    let polygon = clipped(triangle, bottom, bottom + height);
    if polygon.is_empty() { return false; }
    let mut positive = false;
    let mut negative = false;
    for index in 0..polygon.len() {
        let a = polygon[index];
        let b = polygon[(index + 1) % polygon.len()];
        let edge = sub(b, a);
        let q = sub(p, a);
        let side = cross(edge, q);
        positive |= side > 1e-7;
        negative |= side < -1e-7;
        let length = edge[0] * edge[0] + edge[1] * edge[1];
        let t = if length > 1e-12 { ((q[0] * edge[0] + q[1] * edge[1]) / length).clamp(0.0, 1.0) } else { 0.0 };
        if (q[0] - edge[0] * t).hypot(q[1] - edge[1] * t) <= radius { return true; }
    }
    let area: f32 = (0..polygon.len()).map(|i| cross(polygon[i], polygon[(i + 1) % polygon.len()])).sum();
    if area.abs() > 1e-8 && !(positive && negative) { return true; }
    false
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clips_height_and_preserves_empty_bbox_space() {
        let mesh = PreparedMesh::new(Mesh { triangles: vec![[[0.0, 0.0, 0.0], [4.0, 0.0, 0.0], [0.0, 4.0, 0.0]]],
            closed: false, vertex_count: 3 });
        assert!(mesh.occupied([0.5, 0.5], 0.0, 1.8, 0.1));
        assert!(!mesh.occupied([3.5, 3.5], 0.0, 1.8, 0.1));
        assert!(!mesh.occupied([0.5, 0.5], 2.0, 1.8, 0.1));
    }

    #[test]
    fn accepts_million_triangle_static_collection_and_rejects_next_element() {
        let triangle = [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]];
        let mut frames = vec![vec![Mesh {
            triangles: vec![triangle; GEOMETRY_LIMIT], closed: false, vertex_count: GEOMETRY_LIMIT,
        }]];
        assert!(validate(&frames, 100).is_ok());
        frames[0][0].triangles.push(triangle);
        assert!(validate(&frames, 100).is_err());
        frames[0][0].triangles.pop();
        frames[0][0].vertex_count += 1;
        assert!(validate(&frames, 100).is_err());
        frames[0][0].vertex_count = GEOMETRY_LIMIT;
        frames[0].push(Mesh { triangles: vec![triangle], closed: false, vertex_count: 3 });
        assert!(validate(&frames, 100).is_err());
    }
}
