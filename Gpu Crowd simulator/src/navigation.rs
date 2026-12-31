use crate::{Agent, Input, Terrain};
use serde::Serialize;
use std::cmp::Reverse;
use std::collections::{BinaryHeap, HashMap};

const DIRECTIONS: [(isize, isize, u32); 8] = [
    (-1, 0, 10), (1, 0, 10), (0, -1, 10), (0, 1, 10),
    (-1, -1, 14), (-1, 1, 14), (1, -1, 14), (1, 1, 14),
];

#[derive(Serialize)]
pub(crate) struct GridSpec {
    origin: [f32; 2],
    cell: f32,
    width: usize,
    height: usize,
}

pub(crate) struct GridRouter {
    origin: [f32; 2],
    cell: f32,
    width: usize,
    height: usize,
    radius: f32,
    terrain_blocked: Vec<bool>,
    terrain_weights: Vec<f32>,
    terrain_heights: Vec<f32>,
    max_gradient: f32,
    slope_cost: f32,
    has_terrain: bool,
    blocked: Vec<bool>,
    last_obstacles: Option<Vec<[f32; 4]>>,
    flows: HashMap<usize, Vec<u32>>,
    meshes: Vec<crate::collision::PreparedMesh>,
    ground: Vec<f32>,
    body_height: f32,
}

impl GridRouter {
    pub(crate) fn new(input: &Input, paths: &[[f32; 4]]) -> Result<Self, String> {
        let mut low = [f64::INFINITY; 2];
        let mut high = [f64::NEG_INFINITY; 2];
        for point in paths.iter().map(|p| [p[0], p[1]])
            .chain(input.agents.iter().map(|agent| agent.position)) {
            for axis in 0..2 {
                low[axis] = low[axis].min(point[axis] as f64);
                high[axis] = high[axis].max(point[axis] as f64);
            }
        }
        let lateral = input.agents.iter().map(|a| a.lateral.abs()).fold(0.0_f32, f32::max);
        let margin = (input.grid_margin + input.radius + lateral) as f64;
        let cell = input.grid_cell as f64;
        let width = ((high[0] - low[0] + margin * 2.0) / cell).ceil() + 1.0;
        let height = ((high[1] - low[1] + margin * 2.0) / cell).ceil() + 1.0;
        if !width.is_finite() || !height.is_finite()
            || width * height > input.grid_limit as f64 {
            return Err("Navigation grid exceeds Grid Cell Limit; increase cell size or reduce margin".into());
        }
        let width = width as usize;
        let height = height as usize;
        let origin = [(low[0] - margin) as f32, (low[1] - margin) as f32];
        if origin.iter().any(|value| !value.is_finite()) {
            return Err("Navigation grid bounds are not finite".into());
        }
        let mut terrain_blocked = vec![false; width * height];
        let mut terrain_weights = vec![0.0; width * height];
        let mut terrain_heights = vec![0.0; width * height];
        if let Some(terrain) = &input.terrain {
            if terrain.width != width || terrain.height != height
                || terrain.origin != origin || terrain.cell != input.grid_cell {
                return Err("Terrain grid does not match the navigation grid".into());
            }
            terrain_blocked = Self::dilate_terrain(terrain, input.radius);
            terrain_weights.copy_from_slice(&terrain.weights);
            terrain_heights.copy_from_slice(&terrain.heights);
        }
        Ok(Self {
            origin, cell: input.grid_cell, width, height, radius: input.radius,
            terrain_blocked, terrain_weights, terrain_heights,
            max_gradient: input.terrain.as_ref().map_or(f32::MAX, |t| t.max_gradient),
            slope_cost: input.slope_cost,
            has_terrain: input.terrain.is_some(),
            blocked: vec![false; width * height], last_obstacles: None, flows: HashMap::new(),
            meshes: Vec::new(), ground: {
                let mut heights: Vec<_> = input.agents.iter().map(|agent| agent.ground).collect();
                heights.sort_by(f32::total_cmp);
                heights.dedup();
                heights
            }, body_height: input.body_height,
        })
    }

    pub(crate) fn set_meshes(&mut self, meshes: &[crate::collision::Mesh]) {
        if !self.meshes.iter().map(|m| &m.mesh).eq(meshes.iter()) {
            self.meshes = meshes.iter().cloned().map(crate::collision::PreparedMesh::new).collect();
            self.last_obstacles = None;
        }
    }

    pub(crate) fn spec(&self) -> GridSpec {
        GridSpec { origin: self.origin, cell: self.cell, width: self.width, height: self.height }
    }

    fn dilate_terrain(terrain: &Terrain, radius: f32) -> Vec<bool> {
        let width = terrain.width;
        let height = terrain.height;
        let stride = width + 1;
        let mut difference = vec![0_i32; stride * (height + 1)];
        let reach = ((radius / terrain.cell).ceil() as usize).saturating_add(1).min(width.max(height));
        for (index, weight) in terrain.weights.iter().enumerate() {
            let x = index % width;
            let y = index / width;
            let cliff = DIRECTIONS[..4].iter().any(|(dx, dy, _)| {
                let nx = x as isize + dx;
                let ny = y as isize + dy;
                if nx < 0 || ny < 0 || nx >= width as isize || ny >= height as isize {
                    return false;
                }
                let other = ny as usize * width + nx as usize;
                terrain.weights[other] >= 0.0
                    && (terrain.heights[index] - terrain.heights[other]).abs()
                        > terrain.max_gradient * terrain.cell + 1e-5
            });
            if *weight >= 0.0 && !cliff {
                continue;
            }
            let left = x.saturating_sub(reach);
            let right = x.saturating_add(reach).min(width - 1) + 1;
            let bottom = y.saturating_sub(reach);
            let top = y.saturating_add(reach).min(height - 1) + 1;
            difference[bottom * stride + left] += 1;
            difference[bottom * stride + right] -= 1;
            difference[top * stride + left] -= 1;
            difference[top * stride + right] += 1;
        }
        let mut blocked = vec![false; width * height];
        for y in 0..height {
            let mut row = 0;
            for x in 0..width {
                let index = y * stride + x;
                row += difference[index];
                difference[index] = row + if y == 0 { 0 } else { difference[index - stride] };
                blocked[y * width + x] = difference[index] > 0;
            }
        }
        blocked
    }

    fn refresh(&mut self, obstacles: &[[f32; 4]]) {
        if self.last_obstacles.as_deref() == Some(obstacles) {
            return;
        }
        self.last_obstacles = Some(obstacles.to_vec());
        self.blocked.copy_from_slice(&self.terrain_blocked);
        self.flows.clear();
        let clearance = self.radius + self.cell * std::f32::consts::FRAC_1_SQRT_2;
        for bounds in obstacles {
            let x0 = ((bounds[0] - clearance - self.origin[0]) / self.cell - 0.5).floor() as isize;
            let y0 = ((bounds[1] - clearance - self.origin[1]) / self.cell - 0.5).floor() as isize;
            let x1 = ((bounds[2] + clearance - self.origin[0]) / self.cell - 0.5).ceil() as isize;
            let y1 = ((bounds[3] + clearance - self.origin[1]) / self.cell - 0.5).ceil() as isize;
            if x1 < 0 || y1 < 0 || x0 >= self.width as isize || y0 >= self.height as isize {
                continue;
            }
            for y in y0.max(0)..=y1.min(self.height as isize - 1) {
                for x in x0.max(0)..=x1.min(self.width as isize - 1) {
                    self.blocked[y as usize * self.width + x as usize] = true;
                }
            }
        }
        for mesh in &self.meshes {
            let low = mesh.nodes[0].min;
            let high = mesh.nodes[0].max;
            let x0 = ((low[0] - clearance - self.origin[0]) / self.cell).floor() as isize;
            let y0 = ((low[1] - clearance - self.origin[1]) / self.cell).floor() as isize;
            let x1 = ((high[0] + clearance - self.origin[0]) / self.cell).ceil() as isize;
            let y1 = ((high[1] + clearance - self.origin[1]) / self.cell).ceil() as isize;
            for y in y0.max(0)..=y1.min(self.height as isize - 1) {
                for x in x0.max(0)..=x1.min(self.width as isize - 1) {
                    let index = y as usize * self.width + x as usize;
                    let blocked = if self.has_terrain {
                        mesh.occupied(self.center(index), self.terrain_heights[index], self.body_height, clearance)
                    } else {
                        self.ground.iter().any(|ground| mesh.occupied(
                            self.center(index), *ground, self.body_height, clearance))
                    };
                    if blocked {
                        self.blocked[index] = true;
                    }
                }
            }
        }
    }

    fn index(&self, point: [f32; 2]) -> Option<usize> {
        let x = ((point[0] - self.origin[0]) / self.cell).floor() as isize;
        let y = ((point[1] - self.origin[1]) / self.cell).floor() as isize;
        if x < 0 || y < 0 || x >= self.width as isize || y >= self.height as isize {
            None
        } else {
            Some(y as usize * self.width + x as usize)
        }
    }

    fn center(&self, index: usize) -> [f32; 2] {
        [self.origin[0] + (index % self.width) as f32 * self.cell + self.cell * 0.5,
         self.origin[1] + (index / self.width) as f32 * self.cell + self.cell * 0.5]
    }

    fn neighbor(&self, index: usize, dx: isize, dy: isize) -> Option<usize> {
        let x = (index % self.width) as isize;
        let y = (index / self.width) as isize;
        let nx = x + dx;
        let ny = y + dy;
        if nx < 0 || ny < 0 || nx >= self.width as isize || ny >= self.height as isize {
            return None;
        }
        let result = ny as usize * self.width + nx as usize;
        if self.blocked[result] || (dx != 0 && dy != 0
            && (self.blocked[y as usize * self.width + nx as usize]
                || self.blocked[ny as usize * self.width + x as usize]))
            || (self.terrain_heights[result] - self.terrain_heights[index]).abs()
                > self.max_gradient * self.cell * ((dx * dx + dy * dy) as f32).sqrt() + 1e-5 {
            None
        } else {
            Some(result)
        }
    }

    fn build_flow(&self, goal: usize) -> Vec<u32> {
        let mut distance = vec![u32::MAX; self.blocked.len()];
        let mut open = BinaryHeap::new();
        distance[goal] = 0;
        open.push((Reverse(0_u32), goal));
        while let Some((Reverse(cost), index)) = open.pop() {
            if cost != distance[index] {
                continue;
            }
            for (dx, dy, step) in DIRECTIONS {
                if let Some(next) = self.neighbor(index, dx, dy) {
                    let candidate = cost.saturating_add(self.edge_cost(index, next, step));
                    if candidate < distance[next] {
                        distance[next] = candidate;
                        open.push((Reverse(candidate), next));
                    }
                }
            }
        }
        distance
    }

    fn ensure_flow(&mut self, goal: usize) {
        if !self.flows.contains_key(&goal) {
            let flow = self.build_flow(goal);
            let capacity = (64 * 1024 * 1024 / (self.blocked.len() * 4)).clamp(1, 64);
            if self.flows.len() >= capacity {
                self.flows.clear();
            }
            self.flows.insert(goal, flow);
        }
    }

    pub(crate) fn reachable(&mut self, obstacles: &[[f32; 4]],
                            from: [f32; 2], to: [f32; 2]) -> bool {
        self.refresh(obstacles);
        let (Some(start), Some(goal)) = (self.index(from), self.index(to)) else {
            return false;
        };
        if self.blocked[start] || self.blocked[goal] {
            return false;
        }
        if start == goal || (obstacles.is_empty() && !self.has_terrain) {
            return true;
        }
        self.ensure_flow(goal);
        self.flows[&goal][start] != u32::MAX
    }

    fn edge_cost(&self, from: usize, to: usize, step: u32) -> u32 {
        let weight = (self.terrain_weights[from].max(0.0)
            + self.terrain_weights[to].max(0.0)) * 0.5;
        (step as f32 * (1.0 + self.slope_cost * weight)).round() as u32
    }

    fn segment_goal(agent: &Agent, paths: &[[f32; 4]], segment: usize) -> [f32; 2] {
        let start = agent.position[2] as usize;
        let count = agent.position[3] as usize;
        let previous = (segment + count - 1) % count;
        let dx = paths[start + segment][0] - paths[start + previous][0];
        let dy = paths[start + segment][1] - paths[start + previous][1];
        let length = dx.hypot(dy);
        [paths[start + segment][0] + dy / length * agent.meta[1],
         paths[start + segment][1] - dx / length * agent.meta[1]]
    }

    fn goal(agent: &Agent, paths: &[[f32; 4]], input: &Input) -> (usize, [f32; 2]) {
        let count = agent.position[3] as usize;
        let mut segment = agent.meta[0] as usize;
        let mut goal = Self::segment_goal(agent, paths, segment);
        let distance = (agent.position[0] - goal[0]).hypot(agent.position[1] - goal[1]);
        if distance < input.radius.max(input.speed * input.dt * 1.5)
            && (segment + 1 < count || agent.meta[3] != 0.0) {
            segment = (segment + 1) % count;
            goal = Self::segment_goal(agent, paths, segment);
        }
        (segment, goal)
    }

    pub(crate) fn waypoints(&mut self, obstacles: &[[f32; 4]], agents: &[Agent],
                            paths: &[[f32; 4]], input: &Input) -> Vec<[f32; 4]> {
        self.refresh(obstacles);
        if obstacles.is_empty() && self.meshes.is_empty() && !self.has_terrain {
            return vec![[0.0; 4]; agents.len()];
        }
        let mut waypoints = vec![[0.0; 4]; agents.len()];
        let mut groups: HashMap<usize, Vec<(usize, usize, usize)>> = HashMap::new();
        for (index, agent) in agents.iter().enumerate() {
            let position = [agent.position[0], agent.position[1]];
            if agent.meta[2] > 0.5 {
                continue;
            }
            let Some(start) = self.index(position) else {
                waypoints[index][2] = 2.0;
                continue;
            };
            if self.terrain_blocked[start] {
                waypoints[index][2] = 2.0;
                continue;
            }
            if obstacles.iter().any(|b|
                position[0] >= b[0] - self.radius && position[0] <= b[2] + self.radius
                && position[1] >= b[1] - self.radius && position[1] <= b[3] + self.radius) {
                continue;
            }
            if self.blocked[start] {
                continue;
            }
            let joining = agent.join[2] > 0.5;
            let (mut segment, mut goal_position) = if joining {
                (agent.meta[0] as usize, [agent.join[0], agent.join[1]])
            } else {
                Self::goal(agent, paths, input)
            };
            let count = agent.position[3] as usize;
            let mut goal = None;
            for attempt in 0..if joining { 1 } else { count } {
                if attempt > 0 {
                    if segment + 1 >= count && agent.meta[3] == 0.0 {
                        break;
                    }
                    segment = (segment + 1) % count;
                    goal_position = Self::segment_goal(agent, paths, segment);
                }
                if let Some(candidate) = self.index(goal_position) {
                    if !self.blocked[candidate] {
                        goal = Some(candidate);
                        break;
                    }
                }
            }
            let Some(goal) = goal else {
                waypoints[index][2] = 2.0;
                continue;
            };
            if start == goal {
                waypoints[index] = [goal_position[0], goal_position[1], 1.0, (segment + 1) as f32];
                continue;
            }
            groups.entry(goal).or_default().push((index, start, segment));
        }
        for (goal, agents) in groups {
            self.ensure_flow(goal);
            let flow = &self.flows[&goal];
            for (index, start, segment) in agents {
                if flow[start] == u32::MAX {
                    waypoints[index][2] = 2.0;
                    continue;
                }
                let mut best = start;
                let mut cost = u32::MAX;
                for (dx, dy, step) in DIRECTIONS {
                    if let Some(next) = self.neighbor(start, dx, dy) {
                        let candidate = flow[next].saturating_add(self.edge_cost(start, next, step));
                        if flow[next] < flow[start] && candidate < cost {
                            cost = candidate;
                            best = next;
                        }
                    }
                }
                if best == start {
                    waypoints[index][2] = 2.0;
                } else {
                    let point = self.center(best);
                    waypoints[index] = [point[0], point[1], 1.0, (segment + 1) as f32];
                }
            }
        }
        waypoints
    }
}
