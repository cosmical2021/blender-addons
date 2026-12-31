struct Agent {
    position: vec4<f32>,
    velocity: vec4<f32>,
    state: vec4<f32>,
    join: vec4<f32>,
    body: vec4<f32>,
}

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
    padding0: f32,
    padding1: f32,
    padding2: f32,
    attractor: vec4<f32>,
    repeller: vec4<f32>,
    attract_power: f32,
    repel_power: f32,
    gravity: f32,
    slope_slow: f32,
    scatter: vec4<f32>,
    scatter_enabled: u32,
    scatter_probability: f32,
    seed: u32,
    grid_enabled: u32,
    terrain_grid: vec4<f32>,
    terrain_size: vec4<u32>,
    mesh_counts: vec4<u32>,
    body_size: vec4<f32>,
}

@group(0) @binding(0) var<storage, read> source: array<Agent>;
@group(0) @binding(1) var<storage, read_write> destination: array<Agent>;
@group(0) @binding(2) var<storage, read> path: array<vec4<f32>>;
@group(0) @binding(3) var<uniform> params: Params;
@group(0) @binding(4) var<storage, read> obstacles: array<vec4<f32>>;
fn mesh_value(index: u32) -> vec4<f32> { return path[params.mesh_counts.z + index]; }

fn cross2(a: vec2<f32>, b: vec2<f32>) -> f32 { return a.x * b.y - a.y * b.x; }

fn point_segment(p: vec2<f32>, a: vec2<f32>, b: vec2<f32>) -> f32 {
    let edge = b - a;
    let t = clamp(dot(p - a, edge) / max(dot(edge, edge), 1e-20), 0.0, 1.0);
    return distance(p, a + edge * t);
}

fn segment_distance(a: vec2<f32>, b: vec2<f32>, c: vec2<f32>, d: vec2<f32>) -> f32 {
    let ab = b - a;
    let cd = d - c;
    let determinant = cross2(ab, cd);
    if abs(determinant) > 1e-10 {
        let u = cross2(c - a, cd) / determinant;
        let v = cross2(c - a, ab) / determinant;
        if u >= 0.0 && u <= 1.0 && v >= 0.0 && v <= 1.0 { return 0.0; }
    }
    return min(min(point_segment(a, c, d), point_segment(b, c, d)),
               min(point_segment(c, a, b), point_segment(d, a, b)));
}

fn triangle_contact(start: vec2<f32>, finish: vec2<f32>, ground: f32, top: f32, index: u32) -> bool {
    var polygon: array<vec3<f32>, 8>;
    polygon[0] = mesh_value(index).xyz;
    polygon[1] = mesh_value(index + 1u).xyz;
    polygon[2] = mesh_value(index + 2u).xyz;
    var count = 3u;
    for (var plane = 0u; plane < 2u; plane++) {
        var clipped: array<vec3<f32>, 8>;
        var output = 0u;
        let height = select(ground, top, plane == 1u);
        if count == 0u { return false; }
        var previous = polygon[count - 1u];
        for (var j = 0u; j < count; j++) {
            let current = polygon[j];
            let a = select(previous.z >= height, previous.z <= height, plane == 1u);
            let b = select(current.z >= height, current.z <= height, plane == 1u);
            if a != b {
                let t = (height - previous.z) / (current.z - previous.z);
                clipped[output] = mix(previous, current, t);
                output++;
            }
            if b { clipped[output] = current; output++; }
            previous = current;
        }
        polygon = clipped;
        count = output;
    }
    var area = 0.0;
    var positive = false;
    var negative = false;
    for (var j = 0u; j < count; j++) {
        let a = polygon[j].xy;
        let b = polygon[(j + 1u) % count].xy;
        if segment_distance(start, finish, a, b) <= params.radius { return true; }
        let side = cross2(b - a, start - a);
        positive = positive || side > 1e-7;
        negative = negative || side < -1e-7;
        area += cross2(a, b);
    }
    return abs(area) > 1e-8 && !(positive && negative);
}

fn mesh_inside(p: vec3<f32>, header: u32) -> bool {
    if mesh_value(header + 2u).x < 0.5 { return false; }
    let begin = u32(mesh_value(header).w);
    let count = u32(mesh_value(header + 1u).w);
    if count > 8192u {
        let direction = vec3<f32>(1.0, 0.37139068, 0.69474659);
        let nodes = u32(mesh_value(header + 2u).y);
        var stack: array<u32, 32>;
        stack[0] = 0u;
        var top = 1u;
        var winding = 0i;
        loop {
            if top == 0u { break; }
            top--;
            let node = nodes + stack[top] * 2u;
            let low = mesh_value(node);
            let high = mesh_value(node + 1u);
            let near = (low.xyz - vec3<f32>(1e-6) - p) / direction;
            let far = (high.xyz + vec3<f32>(1e-6) - p) / direction;
            if max(0.0, max(near.x, max(near.y, near.z))) > min(far.x, min(far.y, far.z)) { continue; }
            if low.w >= 0.0 {
                stack[top] = u32(high.w);
                stack[top + 1u] = u32(low.w);
                top += 2u;
            } else {
                let triangle = begin + u32(-i32(low.w) - 1i) * 3u;
                let a = mesh_value(triangle).xyz;
                let e1 = mesh_value(triangle + 1u).xyz - a;
                let e2 = mesh_value(triangle + 2u).xyz - a;
                let h = cross(direction, e2);
                let det = dot(e1, h);
                if abs(det) < 1e-20 { continue; }
                let s = p - a;
                let u = dot(s, h) / det;
                let q = cross(s, e1);
                let v = dot(direction, q) / det;
                if u >= 0.0 && v >= 0.0 && u + v <= 1.0 && dot(e2, q) / det > 1e-9 {
                    winding += select(-1i, 1i, det > 0.0);
                }
            }
        }
        return winding != 0i;
    }
    var angle = 0.0;
    for (var j = 0u; j < count; j++) {
        let a = mesh_value(begin + j * 3u).xyz - p;
        let b = mesh_value(begin + j * 3u + 1u).xyz - p;
        let c = mesh_value(begin + j * 3u + 2u).xyz - p;
        let denominator = length(a) * length(b) * length(c)
            + dot(a, b) * length(c) + dot(b, c) * length(a) + dot(c, a) * length(b);
        angle += 2.0 * atan2(dot(a, cross(b, c)), denominator);
    }
    return abs(angle) > 6.2831853;
}

fn mesh_contact(start: vec2<f32>, finish: vec2<f32>, ground: f32, mesh: u32) -> bool {
    let header = mesh * 3u;
    let low = mesh_value(header);
    let high = mesh_value(header + 1u);
    var finish_ground = ground;
    if params.terrain_size.z != 0u { finish_ground = terrain_point(finish).y; }
    let bottom = min(ground, finish_ground);
    let top = max(ground, finish_ground) + params.body_size.x;
    if bottom > high.z || top < low.z
        || !intersects(start, finish, low.xy - vec2<f32>(params.radius), high.xy + vec2<f32>(params.radius)) {
        return false;
    }
    if mesh_inside(vec3<f32>(start, ground + params.body_size.x * 0.5), header) { return true; }
    let nodes = u32(mesh_value(header + 2u).y);
    var stack: array<u32, 32>;
    stack[0] = 0u;
    var pending = 1u;
    loop {
        if pending == 0u { break; }
        pending--;
        let node = nodes + stack[pending] * 2u;
        let node_low = mesh_value(node);
        let node_high = mesh_value(node + 1u);
        if bottom > node_high.z || top < node_low.z
            || !intersects(start, finish, node_low.xy - vec2<f32>(params.radius),
                node_high.xy + vec2<f32>(params.radius)) { continue; }
        if node_low.w < 0.0 {
            if triangle_contact(start, finish, bottom, top,
                u32(low.w) + u32(-i32(node_low.w) - 1i) * 3u) { return true; }
        } else {
            stack[pending] = u32(node_high.w);
            stack[pending + 1u] = u32(node_low.w);
            pending += 2u;
        }
    }
    return false;
}

fn unit(v: vec2<f32>) -> vec2<f32> {
    let n = length(v);
    if n < 0.00001 { return vec2<f32>(0.0); }
    return v / n;
}

fn inside(p: vec2<f32>, low: vec2<f32>, high: vec2<f32>) -> bool {
    return all(p >= low) && all(p <= high);
}

fn intersects(start: vec2<f32>, finish: vec2<f32>, low: vec2<f32>, high: vec2<f32>) -> bool {
    let delta = finish - start;
    var enter = 0.0;
    var exit = 1.0;
    for (var axis = 0u; axis < 2u; axis++) {
        if abs(delta[axis]) < 0.000001 {
            if start[axis] < low[axis] || start[axis] > high[axis] { return false; }
        } else {
            let a = (low[axis] - start[axis]) / delta[axis];
            let b = (high[axis] - start[axis]) / delta[axis];
            enter = max(enter, min(a, b));
            exit = min(exit, max(a, b));
            if enter > exit { return false; }
        }
    }
    return true;
}

fn escape_point(p: vec2<f32>, low: vec2<f32>, high: vec2<f32>) -> vec2<f32> {
    let distances = vec4<f32>(p.x - low.x, high.x - p.x, p.y - low.y, high.y - p.y);
    var best = distances.x;
    var result = vec2<f32>(low.x - 0.05, p.y);
    if distances.y < best { best = distances.y; result = vec2<f32>(high.x + 0.05, p.y); }
    if distances.z < best { best = distances.z; result = vec2<f32>(p.x, low.y - 0.05); }
    if distances.w < best { result = vec2<f32>(p.x, high.y + 0.05); }
    return result;
}

fn terrain_point(p: vec2<f32>) -> vec4<f32> {
    let cell = floor((p - params.terrain_grid.xy) / params.terrain_grid.z);
    if cell.x < 0.0 || cell.y < 0.0
        || cell.x >= f32(params.terrain_size.x) || cell.y >= f32(params.terrain_size.y) {
        return vec4<f32>(-1.0, 0.0, cell);
    }
    let index = u32(cell.y) * params.terrain_size.x + u32(cell.x);
    let base = params.obstacles + params.hits + params.blasts * 2u + params.count;
    let height_base = base + (params.terrain_size.x * params.terrain_size.y + 3u) / 4u;
    let weights = obstacles[base + index / 4u];
    let heights = obstacles[height_base + index / 4u];
    return vec4<f32>(weights[index % 4u], heights[index % 4u], cell);
}

fn terrain_clear(previous: vec2<f32>, next: vec2<f32>) -> bool {
    let diagonal = 0.70710678;
    var offsets = array<vec2<f32>, 9>(
        vec2<f32>(0.0, 0.0), vec2<f32>(1.0, 0.0), vec2<f32>(-1.0, 0.0),
        vec2<f32>(0.0, 1.0), vec2<f32>(0.0, -1.0),
        vec2<f32>(diagonal, diagonal), vec2<f32>(diagonal, -diagonal),
        vec2<f32>(-diagonal, diagonal), vec2<f32>(-diagonal, -diagonal));
    for (var k = 0u; k < 9u; k++) {
        let offset = offsets[k] * params.radius;
        let earlier = terrain_point(previous + offset);
        let later = terrain_point(next + offset);
        let distance_between_cells = distance(earlier.zw, later.zw) * params.terrain_grid.z;
        if earlier.x < 0.0 || later.x < 0.0
            || abs(later.y - earlier.y) > params.terrain_grid.w * distance_between_cells + 0.00001 {
            return false;
        }
    }
    return true;
}

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id: vec3<u32>) {
    let i = id.x;
    if i >= params.count { return; }
    var agent = source[i];
    let p = agent.position.xy;
    var ground = agent.body.x;
    if params.terrain_size.z != 0u { ground = terrain_point(p).y; }
    for (var k = 0u; k < params.blasts; k++) {
        let index = params.obstacles + params.hits + k * 2u;
        let blast = obstacles[index];
        let motion = obstacles[index + 1u];
        let delta = p - blast.xy;
        let distance_to_blast = length(delta);
        if distance_to_blast <= blast.z {
            var direction = unit(delta);
            if distance_to_blast < 0.00001 {
                let angle = f32(i) * 2.399963;
                direction = vec2<f32>(cos(angle), sin(angle));
            }
            var falloff = 1.0;
            if motion.z > 0.0 {
                falloff = pow(max(0.0, 1.0 - distance_to_blast / blast.z), motion.z);
            }
            let impulse = blast.w * falloff;
            agent.state.z = 1.0;
            agent.velocity = vec4<f32>(agent.velocity.xy + direction * motion.x * impulse,
                agent.velocity.z + motion.y * impulse, agent.velocity.w);
        }
    }
    if agent.state.z > 0.5 {
        var velocity = agent.velocity;
        if velocity.w > 0.0 || velocity.z > 0.0 || length(velocity.xy) > 0.0 {
            let new_height = max(0.0, velocity.w + velocity.z * params.dt
                - 0.5 * params.gravity * params.dt * params.dt);
            agent.position = vec4<f32>(p + velocity.xy * params.dt, agent.position.zw);
            velocity.z -= params.gravity * params.dt;
            velocity.w = new_height;
            if new_height <= 0.0 && velocity.z <= 0.0 {
                velocity = vec4<f32>(0.0);
            }
            agent.velocity = velocity;
        }
        destination[i] = agent;
        return;
    }
    let path_start = u32(agent.position.z);
    let path_count = u32(agent.position.w);
    let cyclic = u32(agent.state.w);
    var segment = u32(agent.state.x);
    let previous = (segment + path_count - 1u) % path_count;
    let forward = unit(path[path_start + segment].xy - path[path_start + previous].xy);
    let right = vec2<f32>(forward.y, -forward.x);
    var goal = path[path_start + segment].xy + right * agent.state.y;
    var joining = agent.join.z > 0.5;
    if joining && distance(p, agent.join.xy) < max(params.radius, params.speed * params.dt * 1.5) {
        agent.join.z = 0.0;
        joining = false;
    }
    if joining {
        goal = agent.join.xy;
    } else if distance(p, goal) < max(params.radius, params.speed * params.dt * 1.5) {
        if segment + 1u < path_count || cyclic != 0u {
            segment = (segment + 1u) % path_count;
            let next_previous = (segment + path_count - 1u) % path_count;
            let next_forward = unit(path[path_start + segment].xy - path[path_start + next_previous].xy);
            goal = path[path_start + segment].xy + vec2<f32>(next_forward.y, -next_forward.x) * agent.state.y;
        }
    }
        var scattering = false;
        var random_value = i + params.seed * 747796405u + 2891336453u;
        random_value = ((random_value >> ((random_value >> 28u) + 4u)) ^ random_value) * 277803737u;
        random_value = (random_value >> 22u) ^ random_value;
        let scatter_low = params.scatter.xy - vec2<f32>(params.radius);
        let scatter_high = params.scatter.zw + vec2<f32>(params.radius);
        if params.scatter_enabled != 0u
            && (params.scatter_probability >= 1.0 || f32(random_value) / 4294967295.0 < params.scatter_probability)
            && inside(p, scatter_low, scatter_high) {
            scattering = true;
            let angle = f32(random_value % 6283u) * 0.001;
            let direction = vec2<f32>(cos(angle), sin(angle));
            var distance_x = 1e20;
            var distance_y = 1e20;
            if direction.x > 0.00001 { distance_x = (scatter_high.x - p.x) / direction.x; }
            if direction.x < -0.00001 { distance_x = (scatter_low.x - p.x) / direction.x; }
            if direction.y > 0.00001 { distance_y = (scatter_high.y - p.y) / direction.y; }
            if direction.y < -0.00001 { distance_y = (scatter_low.y - p.y) / direction.y; }
            goal = p + direction * (min(distance_x, distance_y) + params.radius + 0.1);
        }
    var navigation_goal = goal;
    var closest_obstacle = 1e30;
    var escaping = false;
    for (var k = 0u; k < params.obstacles; k++) {
        let box = obstacles[k];
        let low = box.xy - vec2<f32>(params.radius);
        let high = box.zw + vec2<f32>(params.radius);
        if inside(p, low, high) {
            let exit = escape_point(p, low, high);
            if !escaping || distance(p, exit) < closest_obstacle {
                escaping = true;
                closest_obstacle = distance(p, exit);
                navigation_goal = exit;
            }
        } else if !escaping && intersects(p, goal, low, high) {
            let proximity = distance(p, clamp(p, low, high));
            if proximity < closest_obstacle {
                closest_obstacle = proximity;
                let margin = max(0.1, params.radius * 0.5);
                var corners = array<vec2<f32>, 4>(
                    low - vec2<f32>(margin),
                    vec2<f32>(low.x - margin, high.y + margin),
                    vec2<f32>(high.x + margin, low.y - margin),
                    high + vec2<f32>(margin));
                var best_cost = 1e30;
                for (var c = 0u; c < 4u; c++) {
                    let corner = corners[c];
                    if !intersects(p, corner, low, high) {
                        let cost = distance(p, corner) + distance(corner, goal);
                        if cost < best_cost { best_cost = cost; navigation_goal = corner; }
                    }
                }
            }
        }
    }
    var grid_blocked = false;
    for (var k = 0u; k < params.mesh_counts.x; k++) {
        let low = mesh_value(k * 3u).xy - vec2<f32>(params.radius);
        let high = mesh_value(k * 3u + 1u).xy + vec2<f32>(params.radius);
        if mesh_contact(p, p, ground, k) {
            let exit = escape_point(p, low, high);
            if !escaping || distance(p, exit) < closest_obstacle {
                escaping = true;
                closest_obstacle = distance(p, exit);
                navigation_goal = exit;
            }
        } else if !escaping && mesh_contact(p, goal, ground, k) {
            let proximity = distance(p, clamp(p, low, high));
            if proximity < closest_obstacle {
                closest_obstacle = proximity;
                let margin = max(0.1, params.radius * 0.5);
                var corners = array<vec2<f32>, 4>(
                    low - vec2<f32>(margin),
                    vec2<f32>(low.x - margin, high.y + margin),
                    vec2<f32>(high.x + margin, low.y - margin),
                    high + vec2<f32>(margin));
                var best = 1e30;
                for (var c = 0u; c < 4u; c++) {
                    let corner = corners[c];
                    if !mesh_contact(p, corner, ground, k) {
                        let cost = distance(p, corner) + distance(corner, goal);
                        if cost < best { best = cost; navigation_goal = corner; }
                    }
                }
            }
        }
    }
    if params.grid_enabled != 0u && !scattering && !escaping {
        let waypoint = obstacles[params.obstacles + params.hits + params.blasts * 2u + i];
        if waypoint.z > 1.5 {
            grid_blocked = true;
        } else if waypoint.z > 0.5 {
            if waypoint.w > 0.0 {
                segment = u32(waypoint.w) - 1u;
                let route_previous = (segment + path_count - 1u) % path_count;
                let route_forward = unit(path[path_start + segment].xy - path[path_start + route_previous].xy);
                if !joining {
                    goal = path[path_start + segment].xy
                        + vec2<f32>(route_forward.y, -route_forward.x) * agent.state.y;
                }
            }
            navigation_goal = waypoint.xy;
        }
    }
    var speed = params.speed;
    if params.terrain_size.z != 0u {
        speed *= 1.0 - params.slope_slow * max(terrain_point(p).x, 0.0);
    }
    var desired = unit(navigation_goal - p) * speed;
    if cyclic == 0u && segment == path_count - 1u {
        desired *= min(1.0, distance(p, goal) / max(params.radius, 0.01));
    }
    var repel = vec2<f32>(0.0);
    var center = vec2<f32>(0.0);
    var heading = vec2<f32>(0.0);
    var neighbors = 0.0;
    let range = params.radius * 2.0;
    for (var j = 0u; j < params.count; j++) {
        if i == j { continue; }
        let delta = p - source[j].position.xy;
        let d = length(delta);
        let same_path_group = agent.join.w == 0.0
            || (agent.join.w == source[j].join.w && agent.position.z == source[j].position.z);
        if d < params.neighbor_radius && source[j].state.z < 0.5 && same_path_group {
            center += source[j].position.xy;
            heading += source[j].velocity.xy;
            neighbors += 1.0;
        }
        if d < range {
            var direction = unit(delta);
            if d < 0.00001 {
                if i < j { direction = vec2<f32>(1.0, 0.0); }
                else { direction = vec2<f32>(-1.0, 0.0); }
            }
            repel += direction * (1.0 - d / range);
        }
    }
    desired += repel * params.separation;
    if neighbors > 0.0 && !scattering {
        desired += unit(center / neighbors - p) * params.cohesion;
        desired += (heading / neighbors - agent.velocity.xy) * params.alignment;
    }
    let attract_delta = params.attractor.xy - p;
    let attract_distance = length(attract_delta);
    if !scattering && params.attractor.w > 0.0 && attract_distance < params.attractor.z {
        desired += unit(attract_delta) * params.attractor.w
            * pow(1.0 - attract_distance / params.attractor.z, params.attract_power);
    }
    let repel_delta = p - params.repeller.xy;
    let repel_distance = length(repel_delta);
    if !scattering && params.repeller.w > 0.0 && repel_distance < params.repeller.z {
        desired += unit(repel_delta) * params.repeller.w
            * pow(1.0 - repel_distance / params.repeller.z, params.repel_power);
    }
    if grid_blocked { desired = vec2<f32>(0.0); }
    if length(desired) > speed { desired = unit(desired) * speed; }
    let change = desired - agent.velocity.xy;
    let max_change = params.acceleration * params.dt;
    var velocity = desired;
    if length(change) > max_change { velocity = agent.velocity.xy + unit(change) * max_change; }
    let next = p + velocity * params.dt;
    for (var k = 0u; k < params.obstacles; k++) {
        let box = obstacles[k];
        let low = box.xy - vec2<f32>(params.radius);
        let high = box.zw + vec2<f32>(params.radius);
        if inside(p, low, high) {
            if distance(next, escape_point(p, low, high)) >= distance(p, escape_point(p, low, high)) {
                velocity = vec2<f32>(0.0);
            }
        } else if intersects(p, next, low, high) {
            velocity = vec2<f32>(0.0);
        }
    }
    if params.terrain_size.z != 0u {
        let travel = velocity * params.dt;
        let steps = u32(ceil(length(travel) / (params.terrain_grid.z * 0.5)));
        var previous = p;
        for (var step = 1u; step <= steps; step++) {
            let next_step = p + travel * (f32(step) / f32(steps));
            if !terrain_clear(previous, next_step) {
                velocity = vec2<f32>(0.0);
                break;
            }
            previous = next_step;
        }
    }
    for (var k = 0u; k < params.mesh_counts.x; k++) {
        if mesh_contact(p, p, ground, k) {
            let low = mesh_value(k * 3u).xy - vec2<f32>(params.radius);
            let high = mesh_value(k * 3u + 1u).xy + vec2<f32>(params.radius);
            let exit = escape_point(p, low, high);
            if distance(p + velocity * params.dt, exit) >= distance(p, exit) {
                velocity = vec2<f32>(0.0);
            }
        } else if mesh_contact(p, p + velocity * params.dt, ground, k) {
            velocity = vec2<f32>(0.0);
        }
    }
    let mesh_final_position = p + velocity * params.dt;
    for (var k = 0u; k < params.mesh_counts.y; k++) {
        if mesh_contact(p, mesh_final_position, ground, params.mesh_counts.x + k) {
            agent.state.z = 1.0;
        }
    }
    for (var k = 0u; k < params.hits; k++) {
        let box = obstacles[params.obstacles + k];
        let low = box.xy - vec2<f32>(params.radius);
        let high = box.zw + vec2<f32>(params.radius);
        if intersects(p, mesh_final_position, low, high) {
            agent.state.z = 1.0;
        }
    }
    agent.position = vec4<f32>(mesh_final_position, agent.position.zw);
    if agent.state.z > 0.5 { velocity = vec2<f32>(0.0); }
    agent.velocity = vec4<f32>(velocity, 0.0, 0.0);
    agent.state.x = f32(segment);
    destination[i] = agent;
}
