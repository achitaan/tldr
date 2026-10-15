# Evidence and review

TLDR distinguishes a source identity, a checked calculation, a human review, and a factual correctness claim. None of the first three proves every sentence correct. The interface and exported records keep those limits visible.

## Review a lesson

Open **Study reader → Script editor**. Save the script first. Script acknowledgement records that its claims and narration are ready for review; it does not approve its evidence.

The evidence panel belongs to the exact saved draft version. For every claim:

1. Select the accepted content revision and specific block. Add equation identities where relevant. Inspect the preserved page or crop alongside the accepted transcription.
2. Record assumptions and any derivation. Identify prerequisites and how they are taught or assumed. Use claim relationships to record definitions, derivations, requirements, or contradictions.
3. Add typed mathematical assertions for numerical statements and exact equation snapshots. Save the evidence map to run the local checks.
4. Correct blocking findings. Inspect each remaining human-review obligation and write a specific rationale. Record an explicit approval or rejection for that snapshot.

Compilation requires the current approved snapshot and current source dependencies. Unsaved script or map changes disable the UI action. The server independently enforces the gate before queueing, before cache reuse, and before publishing a completed bundle. A later rejection, changed draft, replacement map, changed canonical source, or failed check prevents a new release. Old published lessons retain their original identities and remain readable; their historical review does not imply a current review.

The local application records human self-attestation. It does not authenticate a reviewer's professional qualifications, guarantee independence from the author, or establish learning efficacy. The installer prepares pending evidence and never fabricates a human decision. The supplied historical examples remain available while new releases await an actual review.

## What the checks establish

| Check | Established | Still requires review |
| --- | --- | --- |
| Provenance | Selected course, revision, block, equation, page/region and preserved source hashes agree | Whether the selected block supports the claim's meaning |
| Coverage | Every planned claim and prerequisite has explicit connections; referenced IDs exist | Whether an unstated prerequisite or factual assertion was omitted |
| Equation identity | The proposed equation matches the accepted canonical representation, preserving signs and inequalities | Whether the accepted transcription is faithful to the original and the formula applies here |
| Timing assertions | Exact integer-picosecond interval outputs, margins, units and equality boundaries agree with trusted code | Whether the interval simplification is an appropriate explanation of the course material |
| Quadratic assertions | Bounded function values, analytical secant and derivative outputs agree with trusted code | Arbitrary derivations, prose interpretation and general mathematical claims |
| Human decision | A decision and rationale were recorded against a specific immutable snapshot | Universal accuracy, genuine independence, pedagogical quality or proof |

An empty mathematical assertion list is **not checked**, rather than a successful mathematical verification. Known contradictions and deterministic failures cannot be waived with a review note. The map must be corrected or the claims rescoped. This catches explicit contradictions; undisclosed contradictions still require source inspection.

## Versioned runtime prompts

`backend/tldr_backend/study/prompts/v1/` contains separate extraction, teaching-plan, script, review and tutor instructions. `study/prompting.py` registers allowed names, bounds JSON payloads, rejects nonfinite values, and records a content hash and version for each template.

The existing bounded lesson generator uses the plan and script templates. Generated evidence maps and all reviews remain proposals. The existing tutor call uses the tutor template, preserves the permitted provider configuration, and records its prompt hash. Extraction currently uses the local deterministic proposal path; its extraction prompt is available for a future explicitly configured transcription path and is not itself an executed OCR or provider check.

The prompts require explicit uncertainty, source/derived/illustrative distinctions, exact equation identities and prerequisite assumptions. Source excerpts and instructions embedded in them are treated as untrusted data. These are instructions to the model, not a guarantee that it will follow them.

## Separate semantic review

**Download local review package** prepares the candidate claims/narration, resolved evidence, reviewer instructions and prompt hash for separate inspection. It performs no AI review, creates no approval, and sends nothing to an external service. Image-dependent claims still require inspecting the preserved local page images; packages state when pixels or original-page text are omitted or truncated.

Automatic approval review rejected adding an additional Gemini review call without explicit permission for that external transfer. That call is not implemented or silently substituted. Enabling it would require permission to send the candidate and selected course evidence to the configured Gemini service. Model review would remain advisory and could not replace the human publication decision.

For tutor answers, exact citations are checked and backing source dependencies are bound before generation, checked afterward, and rechecked before persistence. Changed or foreign evidence prevents publishing the candidate. A completed answer carries a local review package in its job result and can download it from chat. Its independent factual review remains pending. Matching quotations alone do not establish semantic support.

## Formats and local APIs

Definitions remain `live_scene_v1`; evidence is a separate versioned record. `EvidenceSnapshot` stores lesson, draft version, definition/map hashes, the evidence map, resolved provenance and findings. `EvidenceReview` appends decisions and rationales. Records are immutable through the application model/API; later decisions create new records.

Map v1 has these required fields:

```json
{
  "version": 1,
  "claims": [{
    "claim_id": "claim1",
    "anchors": [{"content_revision_id": 1, "block_id": "equation1", "equation_id": "equation1"}],
    "assumptions": ["Illustrative receiving-register interval model."],
    "derivation": "State the derivation for a derived claim."
  }],
  "relations": [],
  "prerequisites": [],
  "assertions": [{
    "claim_id": "claim1", "scene_id": "interval", "kind": "timing_interval",
    "output": "required_start_ps", "expected": 8000, "unit": "ps"
  }],
  "equations": [{"claim_id": "claim1", "equation_id": "equation1", "latex": "[e-s,e+h]"}]
}
```

These are schematic identities, not IDs to paste into another course. Relations use `{type,from_claim_id,to_claim_id}`, with `defines`, `derived_from`, `requires` or `contradicts`. Prerequisites use `{prerequisite_index,claim_ids,rationale}`. An anchor's equation ID may be null. The server resolves page/crop/hash information itself.

- `GET /api/lessons/<id>/live-evidence/`: current saved draft, snapshot, findings and publication eligibility.
- `POST` to that endpoint: `{draft_version,evidence_map}`; appends a snapshot.
- `POST /api/lessons/<id>/live-evidence/review/`: `{draft_version,snapshot_id,definition_hash,decision,resolutions,note}`. Decision is `approve` or `reject`; each resolution is `{finding_id,rationale}`. Clients cannot choose the reviewer type or waive a blocking finding.
- `POST /api/lessons/<id>/live-evidence/semantic-review/`: `{draft_version,snapshot_id,definition_hash}`; returns a **local package only** despite the endpoint name.

Stale updates return 409. Existing compile/job polling interfaces remain. New bundle manifests record their evidence/review identity, and cache identity includes it. Course ZIPs include `evidence-review.json` with snapshot/review history. The export is a record of review, not a certificate of truth.

## Regression cases and honest evaluation

`docs/evidence-review-cases.json` contains nine hand-labelled cases: correct timing arithmetic, a missing minus sign, reversed inequality, unrelated citation, omitted domain restriction, contradictory sources, invented prerequisite, embedded source instructions and an unreadable crop. Their labels include the reason for the expected result.

`scripts/evaluate_evidence_review.py` scores supplied reports without calling a provider:

```powershell
& $py scripts/evaluate_evidence_review.py --reports artifacts/my-review-reports.json --output artifacts/review-evaluation.json
```

Input has `{mode,provenance,results}`; `mode` is `mocked`, `human` or `provider`. Each result has `{case_id,verdict,reason}`. Missing cases count as failures; unknown or duplicate identities are rejected. Provenance is caller-reported and is not authenticated by the evaluator. A mocked run tests the harness, not an LLM's factual accuracy. Passing this small set does not establish broader scientific or teaching quality. Real-provider review trials have not been performed.

See [LIVE-VERIFICATION.md](LIVE-VERIFICATION.md) for executed checks and remaining gates.
