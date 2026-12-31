//! The variants, as named sets of rules grouped by family. Each file is a table.

mod binance_cancel;
mod binance_lead;
mod binance_spot;
mod depth;
mod exits;
mod fair_price;
mod favorites;
mod ladders;
mod learned;
mod limits;
mod pair_floor;
mod pair_guards;
mod pair_orders;
mod reference;
mod sales;
mod styles;
mod timing;
mod zones;

#[cfg(test)]
mod tests;

use super::variant::{Rules, Variant};

pub struct Preset {
    pub id: &'static str,
    pub name: &'static str,
    /// One sentence that explains it.
    pub text: &'static str,
    /// Changes the default rules into the ones of this preset.
    set: fn(&mut Rules),
}

const fn preset(
    id: &'static str,
    name: &'static str,
    text: &'static str,
    set: fn(&mut Rules),
) -> Preset {
    Preset {
        id,
        name,
        text,
        set,
    }
}

impl Preset {
    pub fn variant(&self) -> Variant {
        let mut rules = Rules::default();
        (self.set)(&mut rules);
        Variant::new(self.id, self.name, self.text, rules)
    }
}

pub struct Family {
    pub id: &'static str,
    pub title: &'static str,
    tables: &'static [&'static [Preset]],
}

impl Family {
    pub fn presets(&self) -> impl Iterator<Item = &'static Preset> {
        self.tables.iter().flat_map(|table| table.iter())
    }
}

const fn family(
    id: &'static str,
    title: &'static str,
    tables: &'static [&'static [Preset]],
) -> Family {
    Family { id, title, tables }
}

pub const FAMILIES: &[Family] = &[
    family("core", "Quoting styles", &[styles::PRESETS]),
    family("reference", "Inventory references", &[reference::PRESETS]),
    family("timing", "Time windows", &[timing::PRESETS]),
    family("depth", "Depth and pace", &[depth::PRESETS]),
    family("limits", "Limits", &[limits::PRESETS]),
    family("exits", "Selling an excess", &[exits::PRESETS]),
    family(
        "fair-price",
        "Following the price model",
        &[fair_price::PRESETS],
    ),
    family("favorites", "Favorite and outsider", &[favorites::PRESETS]),
    family("sales", "Selling split pairs", &[sales::PRESETS]),
    family("zones", "Price zones", &[zones::PRESETS]),
    family("learned", "Learned zones", &[learned::PRESETS]),
    family("ladders", "Ladders and building up", &[ladders::PRESETS]),
    family(
        "binance",
        "Following Binance",
        &[
            binance_cancel::PRESETS,
            binance_spot::PRESETS,
            binance_lead::PRESETS,
        ],
    ),
    family(
        "pair-seller",
        "Pair sellers",
        &[
            pair_orders::PRESETS,
            pair_guards::PRESETS,
            pair_floor::PRESETS,
        ],
    ),
];

/// The variant with this id.
pub fn find(id: &str) -> Option<Variant> {
    FAMILIES
        .iter()
        .flat_map(Family::presets)
        .find(|preset| preset.id == id)
        .map(Preset::variant)
}
