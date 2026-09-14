//! Error types for the KylinMask engine.

use std::fmt;

/// Category of a masking error.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MaskErrorKind {
    Config,
    Regex,
    Io,
    InvalidArg,
    Other,
}

/// Error returned by engine construction / runtime operations.
#[derive(Debug, Clone)]
pub struct MaskError {
    pub kind: MaskErrorKind,
    pub message: String,
}

impl MaskError {
    pub fn new(kind: MaskErrorKind, message: impl Into<String>) -> Self {
        Self {
            kind,
            message: message.into(),
        }
    }
}

impl fmt::Display for MaskError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "[{:?}] {}", self.kind, self.message)
    }
}

impl std::error::Error for MaskError {}

impl From<serde_json::Error> for MaskError {
    fn from(e: serde_json::Error) -> Self {
        MaskError::new(
            MaskErrorKind::Config,
            format!("config json parse failed: {e}"),
        )
    }
}

impl From<regex::Error> for MaskError {
    fn from(e: regex::Error) -> Self {
        MaskError::new(MaskErrorKind::Regex, format!("regex compile failed: {e}"))
    }
}
