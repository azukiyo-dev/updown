use std::collections::HashSet;

use super::*;

/// Every variant of the list this simulator was built to hold, family by family.
const COUNTS: [(&str, usize); 14] = [
    ("core", 25),
    ("reference", 4),
    ("timing", 17),
    ("depth", 11),
    ("limits", 22),
    ("exits", 4),
    ("fair-price", 21),
    ("favorites", 36),
    ("sales", 7),
    ("zones", 10),
    ("learned", 8),
    ("ladders", 28),
    ("binance", 55),
    ("pair-seller", 111),
];

#[test]
fn no_variant_is_missing() {
    let counts: Vec<(&str, usize)> = FAMILIES
        .iter()
        .map(|family| (family.id, family.presets().count()))
        .collect();
    assert_eq!(counts, COUNTS);
    assert_eq!(COUNTS.iter().map(|(_, n)| n).sum::<usize>(), 359);
}

#[test]
fn every_variant_has_its_own_id_name_and_sentence() {
    let mut seen = HashSet::new();
    let mut texts = HashSet::new();
    for preset in FAMILIES.iter().flat_map(Family::presets) {
        assert!(seen.insert(preset.id), "{}", preset.id);
        let plain = |c: char| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-';
        assert!(preset.id.chars().all(plain), "{}", preset.id);
        assert!(!preset.name.is_empty() && preset.text.ends_with('.'));
        assert!(texts.insert(preset.text), "{}", preset.text);
    }
}

#[test]
fn two_variants_only_share_their_rules_when_one_is_the_control_of_the_other() {
    let variants: Vec<Variant> = FAMILIES
        .iter()
        .flat_map(Family::presets)
        .map(Preset::variant)
        .collect();
    let mut twins = Vec::new();
    for (i, first) in variants.iter().enumerate() {
        for second in &variants[i + 1..] {
            if first.rules() == second.rules() {
                twins.push((first.id(), second.id()));
            }
        }
    }
    assert_eq!(
        twins,
        [("pairs-excess-stop-5", "pairs-excess-stop-5-control")]
    );
}
