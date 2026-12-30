//! Small functions of the signal and of the fair price.

/// Chance that a normal value is under `x`.
pub fn phi(x: f64) -> f64 {
    0.5 * (1.0 + libm::erf(x / std::f64::consts::SQRT_2))
}

/// The value that a normal value is under with a chance `p`: Acklam's approximation,
/// with the constants the model was trained with.
pub fn phi_inv(p: f64) -> f64 {
    const A: [f64; 6] = [
        -3.969683028665376e+01,
        2.209460984245205e+02,
        -2.759285104469687e+02,
        1.38357751867269e+02,
        -3.066479806614716e+01,
        2.506628277459239,
    ];
    const B: [f64; 5] = [
        -5.447609879822406e+01,
        1.615858368580409e+02,
        -1.556989798598866e+02,
        6.680131188771972e+01,
        -1.328068155288572e+01,
    ];
    const C: [f64; 6] = [
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838,
        -2.549671010336059,
        4.374664141464968,
        2.938163982698783,
    ];
    const D: [f64; 4] = [
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996,
        3.754408661907416,
    ];
    let polynomial = |terms: &[f64], x: f64| terms.iter().fold(0.0, |sum, t| sum * x + t);
    let p = p.clamp(1e-6, 1.0 - 1e-6);
    let tail = |p: f64| {
        let q = (-2.0 * p.ln()).sqrt();
        polynomial(&C, q) / (polynomial(&D, q) * q + 1.0)
    };
    if p < 0.02425 {
        tail(p)
    } else if p > 1.0 - 0.02425 {
        -tail(1.0 - p)
    } else {
        let q = p - 0.5;
        let r = q * q;
        polynomial(&A, r) * q / (polynomial(&B, r) * r + 1.0)
    }
}

/// How far the average of the last minute can still go, `seconds_left` before the end,
/// for a price that moves `volatility` dollars in a second.
pub fn average_deviation(volatility: f64, seconds_left: f64) -> f64 {
    if seconds_left > 62.0 {
        return volatility * (seconds_left - 62.0 + 19.5).sqrt();
    }
    let m = (seconds_left - 2.0).clamp(0.0, 59.0);
    volatility * (m * (m + 1.0) * (2.0 * m + 1.0) / 6.0).sqrt() / 60.0
}

pub fn round_to(value: f64, places: i32) -> f64 {
    let factor = 10f64.powi(places);
    (value * factor).round() / factor
}

/// Mean of the squared distance to the mean.
pub fn variance(values: &[f64]) -> f64 {
    let n = values.len() as f64;
    let mean = values.iter().sum::<f64>() / n;
    values.iter().map(|v| (v - mean) * (v - mean)).sum::<f64>() / n
}

pub fn differences(values: &[f64], apart: usize) -> Vec<f64> {
    (apart..values.len())
        .map(|i| values[i] - values[i - apart])
        .collect()
}

/// Number of values up to `x` included, in a list that is mostly in order.
/// The times of the two books are not always in order, and these exact steps give the
/// numbers the model was trained on. `slice::partition_point` steps differently.
pub fn up_to(values: &[f64], x: f64) -> usize {
    let (mut low, mut high) = (0, values.len());
    while low < high {
        let middle = (low + high) / 2;
        if x < values[middle] {
            high = middle;
        } else {
            low = middle + 1;
        }
    }
    low
}

/// Number of values under `x`, with the same steps as `up_to`.
pub fn under(values: &[f64], x: f64) -> usize {
    let (mut low, mut high) = (0, values.len());
    while low < high {
        let middle = (low + high) / 2;
        if values[middle] < x {
            low = middle + 1;
        } else {
            high = middle;
        }
    }
    low
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_inverse_gives_back_the_chance() {
        for (p, x) in [
            (0.01, -2.3263351647899824),
            (0.2, -0.8416212327266185),
            (0.5, 0.0),
            (0.77, 0.7388468486143275),
            (0.99, 2.3263351647899824),
        ] {
            assert!((phi_inv(p) - x).abs() < 1e-12, "{p}");
            assert!((phi(phi_inv(p)) - p).abs() < 1e-6, "{p}");
        }
    }

    #[test]
    fn the_deviation_of_the_average_shrinks_near_the_end() {
        assert!((average_deviation(4.2, 281.6) - 64.94400665188437).abs() < 1e-9);
        assert!((average_deviation(4.2, 40.3) - 9.766724507223493).abs() < 1e-9);
        assert_eq!(average_deviation(4.2, 2.0), 0.0);
    }

    #[test]
    fn counting_in_an_ordered_and_an_unordered_list() {
        let ordered = [1.0, 2.0, 2.0, 3.0];
        assert_eq!((up_to(&ordered, 2.0), under(&ordered, 2.0)), (3, 1));
        assert_eq!((up_to(&ordered, 0.5), under(&ordered, 9.0)), (0, 4));
        assert_eq!(up_to(&[5.0, 1.0, 4.0, 2.0, 3.0], 3.0), 2);
    }
}
