module sampleWinGoTest

go 1.21

require ai.kylinlab/kylinmask v0.0.0

// The published go-any slot: the binding module lives one level under the
// vendor link, with the published core slices beside it at
// ../../vendor/kylinmask/{include,lib}.
replace ai.kylinlab/kylinmask => ../../vendor/kylinmask/go/go
