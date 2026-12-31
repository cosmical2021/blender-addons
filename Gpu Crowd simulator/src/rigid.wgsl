struct Body {
    position: vec4<f32>,
    rotation: vec4<f32>,
    velocity: vec4<f32>,
    angular_velocity: vec4<f32>,
    extents_mass: vec4<f32>,
    timing: vec4<u32>,
}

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

@group(0) @binding(0) var<storage, read> src: array<Body>;
@group(0) @binding(1) var<storage, read_write> dst: array<Body>;
@group(0) @binding(2) var<storage, read_write> hash: array<atomic<u32>>;
@group(0) @binding(3) var<storage, read> scene: array<vec4<f32>>;
@group(0) @binding(4) var<uniform> params: Params;

fn cross3(a: vec3<f32>, b: vec3<f32>) -> vec3<f32> {
    return vec3<f32>(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x);
}

fn rotate(q: vec4<f32>, v: vec3<f32>) -> vec3<f32> {
    let u = q.xyz;
    return v + 2.0 * cross3(u, cross3(u, v) + q.w * v);
}

fn axes(body: Body) -> array<vec3<f32>, 3> {
    return array<vec3<f32>, 3>(
        rotate(body.rotation, vec3<f32>(1.0, 0.0, 0.0)),
        rotate(body.rotation, vec3<f32>(0.0, 1.0, 0.0)),
        rotate(body.rotation, vec3<f32>(0.0, 0.0, 1.0))
    );
}

fn hash_cell(cell: vec3<i32>) -> u32 {
    let x = bitcast<u32>(cell.x);
    let y = bitcast<u32>(cell.y);
    let z = bitcast<u32>(cell.z);
    return (x * 73856093u ^ y * 19349663u ^ z * 83492791u) & (params.buckets - 1u);
}

fn is_active(body: Body) -> bool {
    return params.frame >= body.timing.x && params.frame < body.timing.y;
}

fn body_radius(body: Body) -> f32 {
    return length(body.extents_mass.xyz);
}

fn world_extents(body: Body) -> vec3<f32> {
    let basis = axes(body);
    return abs(basis[0]) * body.extents_mass.x
        + abs(basis[1]) * body.extents_mass.y
        + abs(basis[2]) * body.extents_mass.z;
}

fn contact_slop(body: Body) -> f32 {
    return max(1.0e-5, min(body.extents_mass.x, min(body.extents_mass.y, body.extents_mass.z)) * 0.01);
}

fn inv_mass(body: Body) -> f32 {
    return 1.0 / body.extents_mass.w;
}

fn inv_inertia(body: Body, world: vec3<f32>) -> vec3<f32> {
    let local = rotate(vec4<f32>(-body.rotation.xyz, body.rotation.w), world);
    let e = body.extents_mass.xyz;
    let m = body.extents_mass.w;
    let inv = vec3<f32>(
        3.0 / (m * (e.y * e.y + e.z * e.z)),
        3.0 / (m * (e.x * e.x + e.z * e.z)),
        3.0 / (m * (e.x * e.x + e.y * e.y))
    );
    return rotate(body.rotation, local * inv);
}

fn support(body: Body, direction: vec3<f32>) -> vec3<f32> {
    var basis = axes(body);
    var result = body.position.xyz;
    for (var i = 0u; i < 3u; i++) {
        let projection = dot(direction, basis[i]);
        let side = select(select(-1.0, 1.0, projection >= 0.0), 0.0, abs(projection) < 1.0e-6);
        result += basis[i] * body.extents_mass[i] * side;
    }
    return result;
}

fn box_radius(body: Body, basis: array<vec3<f32>, 3>, axis: vec3<f32>) -> f32 {
    return abs(dot(axis, basis[0])) * body.extents_mass.x
        + abs(dot(axis, basis[1])) * body.extents_mass.y
        + abs(dot(axis, basis[2])) * body.extents_mass.z;
}

fn test_sat_axis(
    axis_input: vec3<f32>,
    delta: vec3<f32>,
    a: Body,
    b: Body,
    basis_a: array<vec3<f32>, 3>,
    basis_b: array<vec3<f32>, 3>,
    minimum: ptr<function, f32>,
    normal: ptr<function, vec3<f32>>
) -> bool {
    let length2 = dot(axis_input, axis_input);
    if (length2 < 1.0e-10) { return true; }
    var axis = axis_input * inverseSqrt(length2);
    let overlap = box_radius(a, basis_a, axis) + box_radius(b, basis_b, axis) - abs(dot(delta, axis));
    if (overlap <= 0.0) { return false; }
    if (overlap < *minimum) {
        if (dot(delta, axis) < 0.0) { axis = -axis; }
        *minimum = overlap;
        *normal = axis;
    }
    return true;
}

fn box_contact(a: Body, b: Body) -> vec4<f32> {
    var ba = axes(a);
    var bb = axes(b);
    let delta = b.position.xyz - a.position.xyz;
    var depth = 1.0e30;
    var normal = vec3<f32>(0.0, 0.0, 1.0);
    for (var i = 0u; i < 3u; i++) {
        if (!test_sat_axis(ba[i], delta, a, b, ba, bb, &depth, &normal)) { return vec4<f32>(0.0); }
        if (!test_sat_axis(bb[i], delta, a, b, ba, bb, &depth, &normal)) { return vec4<f32>(0.0); }
    }
    for (var i = 0u; i < 3u; i++) {
        for (var j = 0u; j < 3u; j++) {
            if (!test_sat_axis(cross3(ba[i], bb[j]), delta, a, b, ba, bb, &depth, &normal)) {
                return vec4<f32>(0.0);
            }
        }
    }
    return vec4<f32>(normal, depth);
}

fn closest_triangle(p: vec3<f32>, a: vec3<f32>, b: vec3<f32>, c: vec3<f32>) -> vec3<f32> {
    let ab = b - a;
    let ac = c - a;
    let ap = p - a;
    let d1 = dot(ab, ap);
    let d2 = dot(ac, ap);
    if (d1 <= 0.0 && d2 <= 0.0) { return a; }
    let bp = p - b;
    let d3 = dot(ab, bp);
    let d4 = dot(ac, bp);
    if (d3 >= 0.0 && d4 <= d3) { return b; }
    let vc = d1 * d4 - d3 * d2;
    if (vc <= 0.0 && d1 >= 0.0 && d3 <= 0.0) { return a + ab * (d1 / (d1 - d3)); }
    let cp = p - c;
    let d5 = dot(ab, cp);
    let d6 = dot(ac, cp);
    if (d6 >= 0.0 && d5 <= d6) { return c; }
    let vb = d5 * d2 - d1 * d6;
    if (vb <= 0.0 && d2 >= 0.0 && d6 <= 0.0) { return a + ac * (d2 / (d2 - d6)); }
    let va = d3 * d6 - d5 * d4;
    if (va <= 0.0 && (d4 - d3) >= 0.0 && (d5 - d6) >= 0.0) {
        return b + (c - b) * ((d4 - d3) / ((d4 - d3) + (d5 - d6)));
    }
    let denom = 1.0 / (va + vb + vc);
    return a + ab * (vb * denom) + ac * (vc * denom);
}

fn triangle_contact(
    body: Body,
    p0: vec3<f32>,
    p1: vec3<f32>,
    p2: vec3<f32>
) -> vec4<f32> {
    var basis = axes(body);
    var verts = array<vec3<f32>, 3>(p0, p1, p2);
    var edges = array<vec3<f32>, 3>(p1 - p0, p2 - p1, p0 - p2);
    let centroid = (p0 + p1 + p2) / 3.0;
    var depth = 1.0e30;
    var normal = vec3<f32>(0.0, 0.0, 1.0);
    for (var i = 0u; i < 3u; i++) {
        var axis = basis[i];
        var low = dot(verts[0], axis);
        var high = low;
        for (var j = 1u; j < 3u; j++) {
            let value = dot(verts[j], axis);
            low = min(low, value);
            high = max(high, value);
        }
        let center = dot(body.position.xyz, axis);
        let radius = box_radius(body, basis, axis);
        let overlap = min(center + radius - low, high - (center - radius));
        if (overlap <= 0.0) { return vec4<f32>(0.0); }
        if (overlap < depth) {
            if (dot(body.position.xyz - centroid, axis) < 0.0) { axis = -axis; }
            depth = overlap;
            normal = axis;
        }
    }
    var plane = cross3(edges[0], edges[1]);
    if (dot(plane, plane) > 1.0e-10) {
        plane = normalize(plane);
        var low = dot(verts[0], plane);
        var high = low;
        for (var j = 1u; j < 3u; j++) {
            let value = dot(verts[j], plane);
            low = min(low, value);
            high = max(high, value);
        }
        let center = dot(body.position.xyz, plane);
        let radius = box_radius(body, basis, plane);
        let overlap = min(center + radius - low, high - (center - radius));
        if (overlap <= 0.0) { return vec4<f32>(0.0); }
        if (overlap < depth) {
            if (dot(body.position.xyz - centroid, plane) < 0.0) { plane = -plane; }
            depth = overlap;
            normal = plane;
        }
    }
    for (var i = 0u; i < 3u; i++) {
        for (var j = 0u; j < 3u; j++) {
            var axis = cross3(basis[i], edges[j]);
            let len2 = dot(axis, axis);
            if (len2 < 1.0e-10) { continue; }
            axis *= inverseSqrt(len2);
            var low = dot(verts[0], axis);
            var high = low;
            for (var k = 1u; k < 3u; k++) {
                let value = dot(verts[k], axis);
                low = min(low, value);
                high = max(high, value);
            }
            let center = dot(body.position.xyz, axis);
            let radius = box_radius(body, basis, axis);
            let overlap = min(center + radius - low, high - (center - radius));
            if (overlap <= 0.0) { return vec4<f32>(0.0); }
            if (overlap < depth) {
                if (dot(body.position.xyz - centroid, axis) < 0.0) { axis = -axis; }
                depth = overlap;
                normal = axis;
            }
        }
    }
    return vec4<f32>(normal, depth);
}

fn apply_static_contact(
    body: ptr<function, Body>,
    normal: vec3<f32>,
    depth: f32,
    point: vec3<f32>,
    surface_velocity: vec3<f32>,
    delta_position: ptr<function, vec3<f32>>
) {
    let r = point - (*body).position.xyz;
    let velocity_at_contact = (*body).velocity.xyz + cross3((*body).angular_velocity.xyz, r);
    let relative = velocity_at_contact - surface_velocity;
    let vn = dot(relative, normal);
    var impulse = vec3<f32>(0.0);
    if (vn < 0.0) {
        let bounce = select(0.0, params.restitution, vn < -0.5);
        let rn = cross3(r, normal);
        let denominator = inv_mass(*body) + dot(cross3(inv_inertia(*body, rn), r), normal);
        let jn = max(0.0, -(1.0 + bounce) * vn / max(denominator, 1.0e-8));
        impulse += normal * jn;
        let tangent_velocity = relative - vn * normal;
        let tangent_speed = length(tangent_velocity);
        if (tangent_speed > 1.0e-7) {
            let tangent = tangent_velocity / tangent_speed;
            let rt = cross3(r, tangent);
            let denom_t = inv_mass(*body) + dot(cross3(inv_inertia(*body, rt), r), tangent);
            let jt = clamp(-tangent_speed / max(denom_t, 1.0e-8), -params.friction * jn, params.friction * jn);
            impulse += tangent * jt;
        }
    }
    (*body).velocity = vec4<f32>((*body).velocity.xyz + impulse * inv_mass(*body), 0.0);
    (*body).angular_velocity = vec4<f32>((*body).angular_velocity.xyz
        + inv_inertia(*body, cross3(r, impulse)), 0.0);
    *delta_position += normal * max(depth - contact_slop(*body), 0.0);
}

@compute @workgroup_size(64)
fn clear_hash(@builtin(global_invocation_id) gid: vec3<u32>) {
    let i = gid.x;
    if (i < params.hash_size) {
        if (i != params.buckets + params.count) {
            atomicStore(&hash[i], 0xffffffffu);
        }
    }
}

@compute @workgroup_size(64)
fn build_hash(@builtin(global_invocation_id) gid: vec3<u32>) {
    let i = gid.x;
    if (i >= params.count) { return; }
    if (!is_active(src[i])) { return; }
    let cell = vec3<i32>(floor(src[i].position.xyz / params.grid_cell));
    let key = hash_cell(cell);
    let previous = atomicExchange(&hash[key], i);
    atomicStore(&hash[params.buckets + i], previous);
}

@compute @workgroup_size(64)
fn integrate(@builtin(global_invocation_id) gid: vec3<u32>) {
    let i = gid.x;
    if (i >= params.count) { return; }
    var body = src[i];
    if (is_active(body)) {
        if (body.timing.z != params.frame) {
            let blast_start = params.nodes_offset + params.node_count * 2u;
            for (var index = 0u; index < params.blast_count; index++) {
                let blast = scene[blast_start + index * 2u];
                let data = scene[blast_start + index * 2u + 1u];
                let delta = body.position.xy - blast.xy;
                let distance = length(delta);
                if (distance <= blast.z) {
                    var direction = vec2<f32>(1.0, 0.0);
                    if (distance > 1.0e-6) {
                        direction = delta / distance;
                    } else {
                        let angle = f32(i) * 2.399963;
                        direction = vec2<f32>(cos(angle), sin(angle));
                    }
                    let attenuation = pow(max(0.0, 1.0 - distance / blast.z), data.z);
                    let strength = blast.w * attenuation;
                    body.velocity.x += direction.x * data.x * strength;
                    body.velocity.y += direction.y * data.x * strength;
                    body.velocity.z += data.y * strength;
                }
            }
            body.timing.z = params.frame;
        }
        if (params.dt > 0.0) {
            body.velocity.z -= params.gravity * params.dt;
            body.position = vec4<f32>(body.position.xyz + body.velocity.xyz * params.dt, 0.0);
            let angular_speed = length(body.angular_velocity.xyz);
            if (angular_speed > 1.0e-8) {
                let half_angle = angular_speed * params.dt * 0.5;
                let delta = vec4<f32>(body.angular_velocity.xyz / angular_speed * sin(half_angle), cos(half_angle));
                let q = body.rotation;
                body.rotation = normalize(vec4<f32>(
                    delta.w * q.xyz + q.w * delta.xyz + cross3(delta.xyz, q.xyz),
                    delta.w * q.w - dot(delta.xyz, q.xyz)
                ));
            }
        }
    }
    dst[i] = body;
}

@compute @workgroup_size(64)
fn solve(@builtin(global_invocation_id) gid: vec3<u32>) {
    let i = gid.x;
    if (i >= params.count) { return; }
    var body = src[i];
    if (!is_active(body)) {
        dst[i] = body;
        return;
    }
    var correction = vec3<f32>(0.0);

    if (params.has_floor != 0u) {
        let point = support(body, vec3<f32>(0.0, 0.0, -1.0));
        let depth = params.floor - point.z;
        if (depth > 0.0) {
            apply_static_contact(&body, vec3<f32>(0.0, 0.0, 1.0), depth,
                vec3<f32>(point.x, point.y, params.floor), vec3<f32>(0.0), &correction);
        }
    }

    let body_cell = vec3<i32>(floor(body.position.xyz / params.grid_cell));
    let body_world_extents = world_extents(src[i]);
    var candidates: array<u32, 128>;
    var candidate_count = 0u;
    for (var x = -1; x <= 1; x++) {
        for (var y = -1; y <= 1; y++) {
            for (var z = -1; z <= 1; z++) {
                let cell = body_cell + vec3<i32>(x, y, z);
                var candidate = atomicLoad(&hash[hash_cell(cell)]);
                var visits = 0u;
                while (candidate != 0xffffffffu && candidate < params.count && visits < params.count) {
                    if (candidate != i) {
                        let other = src[candidate];
                        let other_cell = vec3<i32>(floor(other.position.xyz / params.grid_cell));
                        if (is_active(other) && all(other_cell == cell)
                            && length(src[i].position.xyz - other.position.xyz)
                            <= body_radius(src[i]) + body_radius(other) + 0.005
                            && all(abs(src[i].position.xyz - other.position.xyz)
                                <= body_world_extents + world_extents(other) + vec3<f32>(0.005))) {
                            if (candidate_count < 128u) {
                                var slot = candidate_count;
                                while (slot > 0u && candidates[slot - 1u] > candidate) {
                                    candidates[slot] = candidates[slot - 1u];
                                    slot -= 1u;
                                }
                                candidates[slot] = candidate;
                                candidate_count += 1u;
                            } else {
                                atomicStore(&hash[params.buckets + params.count], 1u);
                            }
                        }
                    }
                    candidate = atomicLoad(&hash[params.buckets + candidate]);
                    visits += 1u;
                }
            }
        }
    }
    for (var candidate_index = 0u; candidate_index < candidate_count; candidate_index++) {
            let contact_body = src[i];
            let other = src[candidates[candidate_index]];
            if (is_active(other) && length(contact_body.position.xyz - other.position.xyz)
                <= body_radius(contact_body) + body_radius(other) + 0.005) {
                var first = contact_body;
                var second = other;
                if (i > candidates[candidate_index]) {
                    first = other;
                    second = contact_body;
                }
                let contact = box_contact(first, second);
                if (contact.w > 0.0) {
                    let normal = select(-contact.xyz, contact.xyz, i < candidates[candidate_index]);
                    let point_a = support(first, contact.xyz);
                    let point_b = support(second, -contact.xyz);
                    let point = (point_a + point_b) * 0.5;
                    let ra = point - contact_body.position.xyz;
                    let rb = point - other.position.xyz;
                    let relative = other.velocity.xyz + cross3(other.angular_velocity.xyz, rb)
                        - contact_body.velocity.xyz - cross3(contact_body.angular_velocity.xyz, ra);
                    let vn = dot(relative, normal);
                    if (vn < 0.0) {
                        let bounce = select(0.0, params.restitution, vn < -0.5);
                        let ra_n = cross3(ra, normal);
                        let rb_n = cross3(rb, normal);
                        let denominator = inv_mass(contact_body) + inv_mass(other)
                            + dot(cross3(inv_inertia(contact_body, ra_n), ra), normal)
                            + dot(cross3(inv_inertia(other, rb_n), rb), normal);
                        let jn = max(0.0, -(1.0 + bounce) * vn / max(denominator, 1.0e-8));
                        var impulse = -normal * jn;
                        let tangent_speed = length(relative - vn * normal);
                        if (tangent_speed > 1.0e-7) {
                            let tangent = (relative - vn * normal) / tangent_speed;
                            let ra_t = cross3(ra, tangent);
                            let rb_t = cross3(rb, tangent);
                            let denom_t = inv_mass(contact_body) + inv_mass(other)
                                + dot(cross3(inv_inertia(contact_body, ra_t), ra), tangent)
                                + dot(cross3(inv_inertia(other, rb_t), rb), tangent);
                            let jt = clamp(-tangent_speed / max(denom_t, 1.0e-8),
                                -params.friction * jn, params.friction * jn);
                            impulse -= tangent * jt;
                        }
                        body.velocity = vec4<f32>(body.velocity.xyz + impulse * inv_mass(contact_body), 0.0);
                        body.angular_velocity = vec4<f32>(body.angular_velocity.xyz
                            + inv_inertia(contact_body, cross3(ra, impulse)), 0.0);
                    }
                    let mass_sum = inv_mass(body) + inv_mass(other);
                    let slop = max(contact_slop(body), contact_slop(other));
                    correction -= normal * (max(contact.w - slop, 0.0) * 0.5 / mass_sum) * inv_mass(body);
                }
            }
    }

    if (params.node_count > 0u) {
        var stack: array<i32, 32>;
        var top = 1;
        stack[0] = 0;
        let radius = body_radius(body);
        while (top > 0) {
            top -= 1;
            let node_index = u32(stack[top]);
            if (node_index >= params.node_count) { continue; }
            let node = scene[params.nodes_offset + node_index * 2u];
            let link = scene[params.nodes_offset + node_index * 2u + 1u];
            let low = node.xyz;
            let high = link.xyz;
            if (any(body.position.xyz + vec3<f32>(radius) < low)
                || any(body.position.xyz - vec3<f32>(radius) > high)) { continue; }
            let left = i32(node.w);
            let right = i32(link.w);
            if (left < 0) {
                let tri_index = u32(-left - 1);
                if (tri_index < params.triangle_count) {
                    let offset = params.triangles_offset + tri_index * 4u;
                    let p0 = scene[offset].xyz;
                    let p1 = scene[offset + 1u].xyz;
                    let p2 = scene[offset + 2u].xyz;
                    let contact = triangle_contact(body, p0, p1, p2);
                    if (contact.w > 0.0) {
                        let point = closest_triangle(support(body, -contact.xyz), p0, p1, p2);
                        apply_static_contact(&body, contact.xyz, contact.w, point,
                            scene[offset + 3u].xyz, &correction);
                    }
                }
            } else {
                if (top < 30) {
                    stack[top] = left;
                    stack[top + 1] = right;
                    top += 2;
                }
            }
        }
    }
    let correction_length = length(correction);
    if (correction_length > body_radius(body) * 0.5) {
        correction *= body_radius(body) * 0.5 / correction_length;
    }
    body.position = vec4<f32>(body.position.xyz + correction, 0.0);
    dst[i] = body;
}
