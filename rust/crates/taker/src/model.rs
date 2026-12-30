//! The learned model, a sum of small decision trees. It tells how much a share of the
//! favored side is expected to gain after a jump, in dollars.

use anyhow::{ensure, Context, Result};
use serde::Deserialize;

pub const INPUTS: usize = 30;

/// The numbers the model reads, in order. `signal.rs` computes them.
pub const NAMES: [&str; INPUTS] = [
    "gap",
    "expected_move",
    "done_move",
    "mid_before",
    "mid_now",
    "ask",
    "spread",
    "seconds_left",
    "volatility",
    "jump_dollars",
    "jump_in_deviations",
    "signed_volume",
    "price_changes_500ms",
    "book_messages_500ms",
    "price_changes_1s",
    "price_changes_5s",
    "price_changes_in_jump",
    "book_messages_in_jump",
    "message_age",
    "price_change_age",
    "spot_move",
    "direction",
    "dollars_at_ask",
    "dollars_within_1_cent",
    "dollars_within_3_cents",
    "levels_within_3_cents",
    "jumps_500ms",
    "jumps_2s",
    "burst_age",
    "burst_largest_gap",
];

/// One list per field, one entry per node. Node 0 is the root.
#[derive(Deserialize)]
struct Tree {
    feature: Vec<usize>,
    threshold: Vec<f64>,
    /// Where a missing number goes: 1 to the left.
    missing_left: Vec<u8>,
    left: Vec<usize>,
    right: Vec<usize>,
    leaf: Vec<u8>,
    value: Vec<f64>,
}

#[derive(Deserialize)]
pub struct Model {
    variables: Vec<String>,
    base: f64,
    trees: Vec<Tree>,
}

impl Tree {
    /// Every node has all its fields, reads a known number and only points forward, so
    /// that a walk through the tree always ends.
    fn is_sound(&self) -> bool {
        let nodes = self.leaf.len();
        let sizes = [
            self.feature.len(),
            self.threshold.len(),
            self.missing_left.len(),
            self.left.len(),
            self.right.len(),
            self.value.len(),
        ];
        nodes > 0
            && sizes.iter().all(|size| *size == nodes)
            && (0..nodes).all(|i| {
                let forward = |child: usize| child > i && child < nodes;
                self.leaf[i] != 0
                    || self.feature[i] < INPUTS && forward(self.left[i]) && forward(self.right[i])
            })
    }

    fn value(&self, numbers: &[f64; INPUTS]) -> f64 {
        let mut node = 0;
        while self.leaf[node] == 0 {
            let number = numbers[self.feature[node]];
            let left = if number.is_nan() {
                self.missing_left[node] != 0
            } else {
                number <= self.threshold[node]
            };
            node = if left {
                self.left[node]
            } else {
                self.right[node]
            };
        }
        self.value[node]
    }
}

impl Model {
    /// The model that comes with the program.
    pub fn load() -> Result<Model> {
        Model::read(include_str!("../model.json"))
    }

    /// A model that always expects the same gain.
    #[cfg(test)]
    pub fn always(value: f64) -> Model {
        Model {
            variables: Vec::new(),
            base: value,
            trees: Vec::new(),
        }
    }

    fn read(text: &str) -> Result<Model> {
        let model: Model = serde_json::from_str(text).context("the model cannot be read")?;
        ensure!(
            model.variables == NAMES,
            "the model reads other numbers than the program computes"
        );
        ensure!(
            model.trees.iter().all(Tree::is_sound),
            "the model has a broken tree"
        );
        Ok(model)
    }

    /// A number that is not known is given as NaN.
    pub fn predict(&self, numbers: &[f64; INPUTS]) -> f64 {
        self.trees
            .iter()
            .fold(self.base, |sum, tree| sum + tree.value(numbers))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(Deserialize)]
    struct Rows {
        rows: Vec<Vec<Option<f64>>>,
        outputs: Vec<f64>,
    }

    #[test]
    fn the_predictions_are_those_of_the_training_library() {
        let model = Model::load().unwrap();
        assert_eq!(model.trees.len(), 500);
        let expected: Rows =
            serde_json::from_str(include_str!("../testdata/model_rows.json")).unwrap();
        assert_eq!(expected.rows.len(), expected.outputs.len());
        assert!(expected.rows.iter().flatten().any(Option::is_none));
        for (row, output) in expected.rows.iter().zip(&expected.outputs) {
            let numbers = std::array::from_fn(|i| row[i].unwrap_or(f64::NAN));
            assert!((model.predict(&numbers) - output).abs() < 1e-9);
        }
    }

    #[test]
    fn a_model_that_does_not_fit_is_refused() {
        let names = serde_json::to_string(&NAMES).unwrap();
        let tree = r#"{"feature":[0],"threshold":[0],"missing_left":[0],"left":[0],"right":[0],"leaf":[0],"value":[0]}"#;
        let looping = format!(r#"{{"variables":{names},"base":0,"trees":[{tree}]}}"#);
        assert!(Model::read(&looping).is_err());
        assert!(Model::read(r#"{"variables":["gap"],"base":0,"trees":[]}"#).is_err());
    }
}
