use crate::{navigation::GridRouter, Agent, Input};

struct Candidate {
    route: usize,
    segment: usize,
    distance: f32,
    join: [f32; 2],
}

fn nearest(position: [f32; 2], lateral: f32, route: usize, paths: &[[f32; 4]],
           info: &[(f32, f32, f32)]) -> Candidate {
    let (start, count, cyclic) = info[route];
    let start = start as usize;
    let count = count as usize;
    let segments = if cyclic != 0.0 { count } else { count - 1 };
    let mut best = Candidate { route, segment: 1, distance: f32::INFINITY, join: [0.0; 2] };
    for segment in 0..segments {
        let next = (segment + 1) % count;
        let a = paths[start + segment];
        let b = paths[start + next];
        let delta = [b[0] - a[0], b[1] - a[1]];
        let length_squared = delta[0] * delta[0] + delta[1] * delta[1];
        let fraction = (((position[0] - a[0]) * delta[0] + (position[1] - a[1]) * delta[1])
            / length_squared).clamp(0.0, 1.0);
        let point = [a[0] + delta[0] * fraction, a[1] + delta[1] * fraction];
        let distance = (position[0] - point[0]).hypot(position[1] - point[1]);
        if distance < best.distance {
            let length = length_squared.sqrt();
            best = Candidate {
                route, segment: next, distance,
                join: [point[0] + delta[1] / length * lateral,
                       point[1] - delta[0] / length * lateral],
            };
        }
    }
    best
}

fn scattering(input: &Input, agent: &Agent, index: usize, frame: u32) -> bool {
    let Some(bounds) = input.scatter.get(frame as usize) else {
        return false;
    };
    let mut value = (index as u32).wrapping_add(input.seed.wrapping_mul(747_796_405))
        .wrapping_add(2_891_336_453);
    value = ((value >> ((value >> 28) + 4)) ^ value).wrapping_mul(277_803_737);
    value = (value >> 22) ^ value;
    let selected = input.scatter_probability >= 1.0
        || (value as f32) / 4_294_967_295.0 < input.scatter_probability;
    selected && agent.position[0] >= bounds[0] - input.radius
        && agent.position[0] <= bounds[2] + input.radius
        && agent.position[1] >= bounds[1] - input.radius
        && agent.position[1] <= bounds[3] + input.radius
}

fn random_choice(seed: u32, agent: usize, ordinal: u32, count: usize) -> usize {
    let mut value = seed ^ (agent as u32).wrapping_mul(0x9e37_79b9)
        ^ ordinal.wrapping_mul(0x85eb_ca6b);
    value ^= value >> 16;
    value = value.wrapping_mul(0x7feb_352d);
    value ^= value >> 15;
    value = value.wrapping_mul(0x846c_a68b);
    value ^= value >> 16;
    value as usize % count
}

pub(crate) fn update(input: &Input, paths: &[[f32; 4]], path_info: &[(f32, f32, f32)],
                     agents: &mut [Agent], active_routes: &mut [usize], router: &mut GridRouter,
                     obstacles: &[[f32; 4]], frame: u32) -> bool {
    let mut changed = false;
    for (index, agent) in agents.iter_mut().enumerate() {
        let Some(group_index) = input.agents[index].switch_group else {
            continue;
        };
        let group = &input.switch_groups[group_index];
        if agent.meta[2] > 0.5 || (frame - 1) % group.interval_frames != 0
            || scattering(input, agent, index, frame) {
            continue;
        }
        let position = [agent.position[0], agent.position[1]];
        let mut candidates: Vec<_> = group.routes.iter().map(|route|
            nearest(position, agent.meta[1], *route, paths, path_info))
            .filter(|candidate| candidate.distance <= group.radius).collect();
        candidates.sort_by(|a, b| a.distance.total_cmp(&b.distance).then(a.route.cmp(&b.route)));
        let mut reachable = Vec::new();
        for candidate in candidates {
            if router.reachable(obstacles, position, candidate.join) {
                reachable.push(candidate);
                if reachable.len() == group.nearest_paths {
                    break;
                }
            }
        }
        if reachable.is_empty() {
            continue;
        }
        let choice = random_choice(input.seed, index, (frame - 1) / group.interval_frames, reachable.len());
        let chosen = &reachable[choice];
        if chosen.route != active_routes[index] || frame == 1 {
            let (start, count, cyclic) = path_info[chosen.route];
            agent.position[2] = start;
            agent.position[3] = count;
            agent.meta[0] = chosen.segment as f32;
            agent.meta[3] = cyclic;
            agent.join = [chosen.join[0], chosen.join[1], 1.0, agent.join[3]];
            active_routes[index] = chosen.route;
            changed = true;
        }
    }
    changed
}

#[cfg(test)]
mod tests {
    use super::nearest;

    #[test]
    fn cyclic_nearest_includes_closing_segment() {
        let paths = [[0.0, 0.0, 0.0, 0.0], [4.0, 0.0, 0.0, 0.0],
                     [4.0, 4.0, 0.0, 0.0]];
        let cyclic = nearest([1.0, 1.2], 0.0, 0, &paths, &[(0.0, 3.0, 1.0)]);
        assert_eq!(cyclic.segment, 0);
        assert!((cyclic.join[0] - 1.1).abs() < 1e-5);
        assert!((cyclic.join[1] - 1.1).abs() < 1e-5);
        let open = nearest([1.0, 1.2], 0.0, 0, &paths, &[(0.0, 3.0, 0.0)]);
        assert_eq!(open.segment, 1);
        assert!(open.distance > cyclic.distance);
    }
}
