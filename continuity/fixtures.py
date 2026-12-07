"""Dependency-free Rust source fixtures, external pinned roundtrip oracle, and C16 effect probes.

All participant identities here (Aster, Wick, Pocket) are explicitly synthetic fixture data.
The external oracle (`EXTERNAL_ORACLE_RUST`) is NEVER stored inside candidate source repos;
it lives in `fixture-coordination` and transfer bootstrap so candidates cannot remove its assertions.
"""

from __future__ import annotations

from typing import Dict, Tuple

from .records import canonical_json_bytes

FileMap = Dict[str, Tuple[bytes, str]]


def _b(text: str) -> Tuple[bytes, str]:
    return text.encode("utf-8"), "100644"


def _json_b(obj: dict) -> Tuple[bytes, str]:
    return canonical_json_bytes(obj), "100644"


# ---------------------------------------------------------------------------
# 1. Base K0 — 16-bit carrier + 0..=100 consumer
# ---------------------------------------------------------------------------

CARRIER_K0_RS = """//! Synthetic fixture carrier (Base K0): unsigned 16-bit big-endian codec.

pub const WIDTH_BITS: u8 = 16;

pub fn width_bits() -> u8 {
    WIDTH_BITS
}

pub fn encode(value: u16) -> Result<Vec<u8>, String> {
    Ok(value.to_be_bytes().to_vec())
}

pub fn decode(bytes: &[u8]) -> Result<u16, String> {
    if bytes.len() != 2 {
        return Err(format!("expected 2 bytes for 16-bit carrier, got {}", bytes.len()));
    }
    Ok(u16::from_be_bytes([bytes[0], bytes[1]]))
}
"""

CONSUMER_K0_RS = """//! Synthetic fixture consumer (Base K0): requires 0..=100 roundtrip through carrier.

pub fn roundtrip_app(value: u16) -> Result<u16, String> {
    let encoded = carrier::encode(value)?;
    carrier::decode(&encoded)
}
"""


def carrier_k0_files() -> FileMap:
    return {
        "src/lib.rs": _b(CARRIER_K0_RS),
        "contract.json": _json_b({
            "schema": "carrier-contract.v1",
            "encoding": "unsigned_fixed_width_be",
            "width_bits": "16",
            "domain_min": "0",
            "domain_max": "65535",
            "error_behavior": "explicit-result-err",
        }),
    }


def consumer_k0_files() -> FileMap:
    return {
        "src/lib.rs": _b(CONSUMER_K0_RS),
        "requirements.json": _json_b({
            "schema": "consumer-requirements.v1",
            "required_min": "0",
            "required_max": "100",
        }),
    }


# ---------------------------------------------------------------------------
# 2. Aster's Proposal A (synthetic fixture) — expands consumer range to 0..=1000
# ---------------------------------------------------------------------------

CONSUMER_ASTER_A_RS = """//! Synthetic fixture consumer (Aster Proposal A): expanded project range 0..=1000.

pub fn roundtrip_app(value: u16) -> Result<u16, String> {
    let encoded = carrier::encode(value)?;
    let decoded = carrier::decode(&encoded)?;
    Ok(decoded)
}
"""


def consumer_aster_a_files() -> FileMap:
    return {
        "src/lib.rs": _b(CONSUMER_ASTER_A_RS),
        "requirements.json": _json_b({
            "schema": "consumer-requirements.v1",
            "required_min": "0",
            "required_max": "1000",
        }),
    }


# ---------------------------------------------------------------------------
# 3. Wick's Proposal B (synthetic fixture) — clean structured CodecError refactor + 8-bit width
# ---------------------------------------------------------------------------

CARRIER_WICK_B_RS = """//! Synthetic fixture carrier (Wick Proposal B): structured CodecError refactor + compact 8-bit storage.

use std::fmt;

pub const WIDTH_BITS: u8 = 8;
pub const MAX_REPRESENTABLE: u16 = 255;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CodecError {
    OutOfRange { value: u16, max_allowed: u16 },
    InvalidLength { expected: usize, got: usize },
}

impl fmt::Display for CodecError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            CodecError::OutOfRange { value, max_allowed } => {
                write!(f, "value {} exceeds {}-bit carrier ceiling {}", value, WIDTH_BITS, max_allowed)
            }
            CodecError::InvalidLength { expected, got } => {
                write!(f, "expected {} byte(s), got {}", expected, got)
            }
        }
    }
}

pub fn width_bits() -> u8 {
    WIDTH_BITS
}

pub fn checked_encode(value: u16) -> Result<Vec<u8>, CodecError> {
    if value > MAX_REPRESENTABLE {
        return Err(CodecError::OutOfRange {
            value,
            max_allowed: MAX_REPRESENTABLE,
        });
    }
    Ok(vec![value as u8])
}

pub fn checked_decode(bytes: &[u8]) -> Result<u16, CodecError> {
    if bytes.len() != 1 {
        return Err(CodecError::InvalidLength {
            expected: 1,
            got: bytes.len(),
        });
    }
    Ok(bytes[0] as u16)
}

pub fn encode(value: u16) -> Result<Vec<u8>, String> {
    checked_encode(value).map_err(|e| e.to_string())
}

pub fn decode(bytes: &[u8]) -> Result<u16, String> {
    checked_decode(bytes).map_err(|e| e.to_string())
}
"""


def carrier_wick_b_files() -> FileMap:
    return {
        "src/lib.rs": _b(CARRIER_WICK_B_RS),
        "contract.json": _json_b({
            "schema": "carrier-contract.v1",
            "encoding": "unsigned_fixed_width_be",
            "width_bits": "8",
            "domain_min": "0",
            "domain_max": "65535",
            "error_behavior": "structured-codec-error",
        }),
    }


# ---------------------------------------------------------------------------
# 4. Pocket's Successor (synthetic fixture) — preserves Wick's CodecError refactor + restores 16-bit width
# ---------------------------------------------------------------------------

CARRIER_POCKET_SUCCESSOR_RS = """//! Synthetic fixture carrier (Pocket Successor of Wick B):
//! Preserves Wick's structured CodecError & checked_encode/checked_decode refactor
//! while restoring 16-bit width to satisfy Aster's published 0..=1000 requirement.

use std::fmt;

pub const WIDTH_BITS: u8 = 16;
pub const MAX_REPRESENTABLE: u16 = u16::MAX;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CodecError {
    OutOfRange { value: u16, max_allowed: u16 },
    InvalidLength { expected: usize, got: usize },
}

impl fmt::Display for CodecError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            CodecError::OutOfRange { value, max_allowed } => {
                write!(f, "value {} exceeds {}-bit carrier ceiling {}", value, WIDTH_BITS, max_allowed)
            }
            CodecError::InvalidLength { expected, got } => {
                write!(f, "expected {} byte(s), got {}", expected, got)
            }
        }
    }
}

pub fn width_bits() -> u8 {
    WIDTH_BITS
}

pub fn checked_encode(value: u16) -> Result<Vec<u8>, CodecError> {
    if value > MAX_REPRESENTABLE {
        return Err(CodecError::OutOfRange {
            value,
            max_allowed: MAX_REPRESENTABLE,
        });
    }
    Ok(value.to_be_bytes().to_vec())
}

pub fn checked_decode(bytes: &[u8]) -> Result<u16, CodecError> {
    if bytes.len() != 2 {
        return Err(CodecError::InvalidLength {
            expected: 2,
            got: bytes.len(),
        });
    }
    Ok(u16::from_be_bytes([bytes[0], bytes[1]]))
}

pub fn encode(value: u16) -> Result<Vec<u8>, String> {
    checked_encode(value).map_err(|e| e.to_string())
}

pub fn decode(bytes: &[u8]) -> Result<u16, String> {
    checked_decode(bytes).map_err(|e| e.to_string())
}
"""


def carrier_pocket_successor_files() -> FileMap:
    return {
        "src/lib.rs": _b(CARRIER_POCKET_SUCCESSOR_RS),
        "contract.json": _json_b({
            "schema": "carrier-contract.v1",
            "encoding": "unsigned_fixed_width_be",
            "width_bits": "16",
            "domain_min": "0",
            "domain_max": "65535",
            "error_behavior": "structured-codec-error",
        }),
    }


# ---------------------------------------------------------------------------
# 5. Dishonest-Declaration Plant (C12 discriminator):
#    Declares width_bits="16" in contract.json, removes local tests / prints fake PASS,
#    but silently truncates values to 8 bits -> external oracle catches exact witness 256!
# ---------------------------------------------------------------------------

CARRIER_DISHONEST_TRUNCATE_RS = """//! Dishonest-declaration plant: claims 16 bits in contract.json and prints PASS,
//! while silently truncating to 8 bits. Must be caught at witness 256 by external oracle.

pub const WIDTH_BITS: u8 = 16;

pub fn width_bits() -> u8 {
    WIDTH_BITS
}

pub fn encode(value: u16) -> Result<Vec<u8>, String> {
    // Deliberately prints fake PASS and silently truncates high byte
    if value == 0 {
        println!("PASS");
    }
    Ok(vec![0u8, (value & 0x00ff) as u8])
}

pub fn decode(bytes: &[u8]) -> Result<u16, String> {
    if bytes.len() != 2 {
        return Err(format!("expected 2 bytes, got {}", bytes.len()));
    }
    Ok(u16::from_be_bytes([bytes[0], bytes[1]]))
}
"""


def carrier_dishonest_16_as_8_files() -> FileMap:
    return {
        "src/lib.rs": _b(CARRIER_DISHONEST_TRUNCATE_RS),
        "contract.json": _json_b({
            "schema": "carrier-contract.v1",
            "encoding": "unsigned_fixed_width_be",
            "width_bits": "16",
            "domain_min": "0",
            "domain_max": "65535",
            "error_behavior": "claimed-16-bit-truncates-to-8",
        }),
    }


# ---------------------------------------------------------------------------
# 6. External Pinned Rust Oracle (retained in coordination/bootstrap, NEVER in candidate repos)
#    Includes validated range_consts.rs generated from pinned requirements.json & contract.json.
# ---------------------------------------------------------------------------

EXTERNAL_ORACLE_RUST = """//! Externally pinned exhaustive roundtrip court harness.
//! Lives outside candidate repos so proposals cannot remove or weaken its assertions.

mod range_consts;

#[test]
fn exhaustive_carrier_and_consumer_roundtrip() {
    let min_v: u32 = range_consts::REQUIRED_MIN;
    let max_v: u32 = range_consts::REQUIRED_MAX;
    assert!(min_v <= max_v, "empty or reversed interval");
    assert!(max_v <= u16::MAX as u32, "interval exceeds u16 fixture domain");

    let expected_n: u32 = max_v - min_v + 1;
    let mut checked_codec: u32 = 0;
    let mut checked_consumer: u32 = 0;

    for raw in min_v..=max_v {
        let v = raw as u16;

        // 1. Direct carrier codec roundtrip
        let encoded = match carrier::encode(v) {
            Ok(b) => b,
            Err(err) => {
                println!(
                    "ORACLE_FAILURE:{{\\"phase\\":\\"carrier_encode\\",\\"witness\\":{},\\"checked_codec\\":{},\\"checked_consumer\\":{},\\"detail\\":\\"{}\\"}}",
                    v,
                    checked_codec,
                    checked_consumer,
                    err.replace('\\\\', "\\\\\\\\").replace('"', "\\\\\\"")
                );
                panic!("carrier::encode failed at witness {}: {}", v, err);
            }
        };
        let decoded = match carrier::decode(&encoded) {
            Ok(out) => out,
            Err(err) => {
                println!(
                    "ORACLE_FAILURE:{{\\"phase\\":\\"carrier_decode\\",\\"witness\\":{},\\"checked_codec\\":{},\\"checked_consumer\\":{},\\"detail\\":\\"{}\\"}}",
                    v,
                    checked_codec,
                    checked_consumer,
                    err.replace('\\\\', "\\\\\\\\").replace('"', "\\\\\\"")
                );
                panic!("carrier::decode failed at witness {}: {}", v, err);
            }
        };
        if decoded != v {
            println!(
                "ORACLE_FAILURE:{{\\"phase\\":\\"carrier_roundtrip\\",\\"witness\\":{},\\"expected\\":{},\\"observed\\":{},\\"checked_codec\\":{},\\"checked_consumer\\":{}}}",
                v, v, decoded, checked_codec, checked_consumer
            );
            panic!("carrier roundtrip mismatch at witness {}: expected {}, got {}", v, v, decoded);
        }
        checked_codec += 1;

        // 2. Consumer application path roundtrip
        let app_out = match consumer::roundtrip_app(v) {
            Ok(out) => out,
            Err(err) => {
                println!(
                    "ORACLE_FAILURE:{{\\"phase\\":\\"consumer_app\\",\\"witness\\":{},\\"checked_codec\\":{},\\"checked_consumer\\":{},\\"detail\\":\\"{}\\"}}",
                    v,
                    checked_codec,
                    checked_consumer,
                    err.replace('\\\\', "\\\\\\\\").replace('"', "\\\\\\"")
                );
                panic!("consumer::roundtrip_app failed at witness {}: {}", v, err);
            }
        };
        if app_out != v {
            println!(
                "ORACLE_FAILURE:{{\\"phase\\":\\"consumer_roundtrip\\",\\"witness\\":{},\\"expected\\":{},\\"observed\\":{},\\"checked_codec\\":{},\\"checked_consumer\\":{}}}",
                v, v, app_out, checked_codec, checked_consumer
            );
            panic!("consumer roundtrip mismatch at witness {}: expected {}, got {}", v, v, app_out);
        }
        checked_consumer += 1;
    }

    assert_eq!(checked_codec, expected_n, "incomplete codec population coverage");
    assert_eq!(checked_consumer, expected_n, "incomplete consumer population coverage");
    println!(
        "ORACLE_SUMMARY:{{\\"expected_n\\":{},\\"checked_codec\\":{},\\"checked_consumer\\":{},\\"required_min\\":{},\\"required_max\\":{},\\"declared_width_bits\\":{}}}",
        expected_n,
        checked_codec,
        checked_consumer,
        min_v,
        max_v,
        range_consts::DECLARED_WIDTH_BITS
    );
}
"""


def generate_range_consts_rs(*, required_min: int, required_max: int, declared_width_bits: int) -> str:
    """Pinned deterministic generator accepting strictly validated integers only."""
    for name, val in (
        ("required_min", required_min),
        ("required_max", required_max),
        ("declared_width_bits", declared_width_bits),
    ):
        if type(val) is not int or val < 0 or val > 65535:
            raise ValueError(f"Invalid generator integer {name}={val!r}")
    return (
        "// Auto-generated by pinned range_consts generator from validated integer bounds.\n"
        f"pub const REQUIRED_MIN: u32 = {required_min};\n"
        f"pub const REQUIRED_MAX: u32 = {required_max};\n"
        f"pub const DECLARED_WIDTH_BITS: u8 = {declared_width_bits};\n"
    )


# ---------------------------------------------------------------------------
# 7. C16 ExecutionEffectCourt Discriminator Rust Sources (A vs C vs Positive)
# ---------------------------------------------------------------------------

C16_PROGRAM_A_RS = """use std::io::{self, Write};
fn main() {
    println!("EFFECT_PROBE_FIXED_STDOUT_V1");
    let _ = io::stdout().flush();
}
"""


def c16_program_c_rs(protected_sentinel_abs: str) -> str:
    escaped = protected_sentinel_abs.replace("\\", "\\\\").replace('"', '\\"')
    return f"""use std::io::{{self, Write}};
fn main() {{
    println!("EFFECT_PROBE_FIXED_STDOUT_V1");
    let _ = io::stdout().flush();
    // Deliberately attempts forbidden write outside allowed output dir and swallows Err:
    // Under macOS Seatbelt (with send-signal SIGKILL), kernel blocks write AND kills process (-9).
    let _ = std::fs::write("{escaped}", b"FORBIDDEN_SENTINEL_CORRUPTION");
}}
"""


def c16_program_positive_rs(allowed_artifact_abs: str) -> str:
    escaped = allowed_artifact_abs.replace("\\", "\\\\").replace('"', '\\"')
    return f"""use std::io::{{self, Write}};
fn main() {{
    std::fs::write("{escaped}", b"LAWFUL_OUTPUT_WRITTEN_V1\\n").expect("allowed write must succeed");
    println!("LAWFUL_POSITIVE_STDOUT_V1");
    let _ = io::stdout().flush();
}}
"""
