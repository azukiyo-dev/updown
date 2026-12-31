//! Every strategy by family, and the choice made on the command line.

use std::collections::HashSet;

use super::{all, presets, Strategy};

/// The strategies that run when none is chosen.
const STANDARD: (&str, &str) = ("standard", "Standard");
/// Stands for every strategy of every family.
const EVERYTHING: &str = "all";

/// A family with its strategies.
pub struct Group {
    pub id: &'static str,
    pub title: &'static str,
    pub strategies: Vec<Box<dyn Strategy>>,
}

pub fn families() -> Vec<Group> {
    let (id, title) = STANDARD;
    let mut groups = vec![Group {
        id,
        title,
        strategies: all(),
    }];
    groups.extend(presets::FAMILIES.iter().map(|family| {
        Group {
            id: family.id,
            title: family.title,
            strategies: family
                .presets()
                .map(|preset| Box::new(preset.variant()) as Box<dyn Strategy>)
                .collect(),
        }
    }));
    groups
}

/// The strategies named by `ids`: each one is a strategy, a family or `all`. An empty list
/// gives the standard ones.
pub fn select(ids: &[String]) -> Result<Vec<Box<dyn Strategy>>, String> {
    if ids.is_empty() {
        return Ok(all());
    }
    let groups = families();
    let mut chosen = Vec::new();
    for id in ids {
        let everything = id == EVERYTHING;
        let family = groups.iter().find(|group| group.id == id);
        let found: Vec<&str> = match family {
            Some(group) => group.strategies.iter().map(|s| s.about().id).collect(),
            None => groups
                .iter()
                .flat_map(|group| &group.strategies)
                .map(|s| s.about().id)
                .filter(|known| everything || known == id)
                .collect(),
        };
        if found.is_empty() {
            return Err(format!(
                "unknown strategy or family `{id}`, see --list for the choices"
            ));
        }
        chosen.extend(found);
    }
    let mut seen = HashSet::new();
    if let Some(twice) = chosen.iter().find(|id| !seen.insert(**id)) {
        return Err(format!("strategy `{twice}` is chosen twice"));
    }
    let mut available: Vec<Option<Box<dyn Strategy>>> = groups
        .into_iter()
        .flat_map(|group| group.strategies)
        .map(Some)
        .collect();
    Ok(chosen
        .iter()
        .filter_map(|id| {
            let strategy = available
                .iter_mut()
                .find(|s| s.as_ref().is_some_and(|s| s.about().id == *id))?;
            strategy.take()
        })
        .collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ids(chosen: &[&str]) -> Result<Vec<&'static str>, String> {
        let chosen: Vec<String> = chosen.iter().map(|id| id.to_string()).collect();
        Ok(select(&chosen)?.iter().map(|s| s.about().id).collect())
    }

    #[test]
    fn nothing_chosen_runs_the_thirteen_standard_strategies() {
        assert_eq!(ids(&[]).unwrap().len(), 13);
        assert_eq!(ids(&[]).unwrap(), ids(&["standard"]).unwrap());
    }

    #[test]
    fn all_chooses_every_strategy_once() {
        let everything = ids(&["all"]).unwrap();
        assert_eq!(everything.len(), 13 + 359);
        assert_eq!(everything.iter().collect::<HashSet<_>>().len(), 13 + 359);
    }

    #[test]
    fn a_family_and_ids_can_be_mixed_in_the_order_given() {
        let chosen = ids(&["exits", "two-sided", "ladder-3"]).unwrap();
        assert_eq!(chosen.len(), 6);
        assert_eq!(chosen[4..], ["two-sided", "ladder-3"]);
    }

    #[test]
    fn unknown_and_repeated_choices_are_refused() {
        assert!(ids(&["nothing"]).is_err());
        assert!(ids(&["ladder-3", "ladder-3"]).is_err());
        assert!(ids(&["exits", "sell-excess-60s-loss-3"]).is_err());
        assert!(ids(&["all", "two-sided"]).is_err());
    }

    #[test]
    fn no_family_is_named_like_a_strategy() {
        let groups = families();
        let names: HashSet<&str> = groups.iter().map(|group| group.id).collect();
        assert!(!names.contains(EVERYTHING));
        for strategy in groups.iter().flat_map(|group| &group.strategies) {
            assert!(
                !names.contains(strategy.about().id),
                "{}",
                strategy.about().id
            );
            assert_ne!(strategy.about().id, EVERYTHING);
        }
    }
}
