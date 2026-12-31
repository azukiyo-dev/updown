//! What `--list` prints.

use crate::strategy;

pub fn list() -> String {
    let groups = strategy::families();
    let width = groups
        .iter()
        .flat_map(|group| &group.strategies)
        .map(|s| s.about().id.len())
        .max()
        .unwrap_or(0);
    let mut list = String::new();
    for group in &groups {
        list += &format!(
            "{} ({}): {} strategies\n",
            group.title,
            group.id,
            group.strategies.len()
        );
        for strategy in &group.strategies {
            let about = strategy.about();
            list += &format!("  {:<width$}  {}\n", about.id, about.text);
        }
        list.push('\n');
    }
    list + "Give --strategies ids, the family names in parentheses above, or all.\n"
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_strategy_is_listed_once_under_its_family() {
        let list = list();
        let ids: Vec<&str> = list
            .lines()
            .filter_map(|line| line.strip_prefix("  ")?.split_whitespace().next())
            .collect();
        assert_eq!(ids.len(), 372);
        assert!(list.starts_with("Standard (standard): 13 strategies\n"));
        assert!(list.contains("Pair sellers (pair-seller): 111 strategies\n"));
    }
}
