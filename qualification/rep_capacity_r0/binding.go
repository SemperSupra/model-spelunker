// Package capacity qualifies a narrow final-request evidence binding over the
// existing HMRC policy. It neither admits inference nor manages a serving queue.
// Caller-supplied count and runtime witnesses still need independent production
// authentication. The R0 fixtures establish consistency, not native tokenization.
package capacity

import (
 "crypto/sha256"
 "encoding/hex"
 "errors"
 "time"

 hmrc "example.com/sempersupra/hmrc-r0"
 telemetry "example.com/sempersupra/hmrc-telemetry-r0"
)

var ErrBinding = errors.New("final request/count/configuration binding mismatch")
var ErrCapacity = errors.New("capacity witness unknown, stale or incompatible")

type Identity struct {
 Model string
 Tokenizer string
 Template string
 EngineGeneration string
}

type CountEvidence struct {
 Identity Identity
 ContextGeneration uint64
 PayloadDigest string
 Tokens int
 // Provenance identifies a caller-authenticated count witness. Its existence
 // is checked here, but this package does not authenticate that witness.
 Provenance string
}

type CapacityEvidence struct {
 Observation telemetry.Observation
 EngineGeneration string
 ObservedAt time.Time
}

func Digest(payload []byte) string {
 sum := sha256.Sum256(payload)
 return "sha256:" + hex.EncodeToString(sum[:])
}

// Evaluate requires a fresh final count for the exact submitted byte sequence.
// A later hook mutation or different model/template requires recounting.
// It returns a semantic-policy proposal only, never a serving permit.
func Evaluate(s hmrc.Snapshot, final []byte, id Identity, count CountEvidence,
 cap CapacityEvidence, forecast hmrc.Forecast, now time.Time, maxAge time.Duration) (hmrc.Decision, error) {
 if len(final)==0 || len(final)>1024*1024 || id.Model=="" ||
  id.Tokenizer=="" || id.Template=="" || id.EngineGeneration=="" ||
  count.Identity!=id || count.ContextGeneration!=s.Generation ||
  count.PayloadDigest!=Digest(final) || count.Tokens<=0 || count.Provenance=="" {
  return hmrc.Decision{}, ErrBinding
 }
 total := 0
 for _, u := range s.Units {
  if u.Tokens<=0 || u.Tokens>s.EffectiveCapacity-total {
   return hmrc.Decision{}, ErrBinding
  }
  total += u.Tokens
 }
 if total!=count.Tokens { return hmrc.Decision{}, ErrBinding }
 // R0 only binds the already-present llama.cpp props adapter. TotalSlots is
 // deliberately ignored: a configured slot count is not currently free credit.
 observed := cap.Observation.ReportedDefaultSlotContextTokens
 if cap.Observation.Schema!="hmrc-telemetry-r0" || cap.Observation.Engine!="llama.cpp" ||
  cap.EngineGeneration!=id.EngineGeneration || observed==nil || *observed<=0 ||
  s.EffectiveCapacity<=0 || s.EffectiveCapacity>*observed ||
  maxAge<=0 || cap.ObservedAt.IsZero() || now.IsZero() || now.Before(cap.ObservedAt) ||
  now.Sub(cap.ObservedAt)>maxAge {
  return hmrc.Decision{}, ErrCapacity
 }
 return hmrc.Propose(s,forecast)
}

