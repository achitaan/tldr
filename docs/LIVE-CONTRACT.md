# Live study implementation contract

Working implementation agreement, version 1. Legacy endpoints and schemas remain unchanged.

Evidence snapshots, human decisions and local semantic review packages extend this agreement without changing definition v1. See [EVIDENCE-REVIEW.md](EVIDENCE-REVIEW.md) for the map/API contracts. New compilation requires a current human-approved evidence snapshot; existing published revisions remain readable.

## Content

`ContentRevision`: source FK, number, source_digest, document JSON, accepted boolean,
parent nullable FK, created_at. Immutable snapshots; POST creates new revisions.
Document: `{version:1,title,blocks:[...]}`. Blocks have `id`, `kind`, `page_id`,
`region_id` (optional), `raw`, `provenance` (`embedded|ocr|manual|generated`),
`review` (`pending|accepted|uncertain`), `issues:string[]`, and optional `bbox:[x,y,w,h]`.
Kinds/fields: heading (`text`,`level`), paragraph (`text`, `inline_math:[{id,latex}]` optional,
placeholders `{{equation-id}}`), equation (`latex`,`label`), list (`items:string[]`),
table (`headers:string[]`,`rows:string[][]`), figure (`caption`), derivation
(`steps:[{id,latex,text}]`). No arbitrary HTML. IDs are stable within source history.

GET/POST `/api/sources/{id}/content/`: GET revisions newest first; POST
`{base_revision_id:number|null,document,accept:boolean}`. Conflicts return 409.
POST `/api/sources/{id}/content/extract/`: proposals only, never automatic acceptance.
GET `/api/content/{id}/tex/`: ZIP containing main.tex and local figures; errors enumerate unsupported content.
Content response `{id,source,number,source_digest,document,accepted,parent,created_at}`.
Accepted search projection is separate from legacy raw page quotations.

## Live definitions and bundles

Revision gains `format` (`legacy_manim` default or `live_scene_v1`), nullable `spec`,
nullable `live_definition`, nullable `live_manifest`. Live revisions have spec=null;
legacy revisions have live_definition/live_manifest=null. New live revisions are
created only after successful compilation. Draft model `LiveDraft` belongs to Lesson,
has `version` optimistic lock and `definition` JSON.

Definition `{version:1,title,purpose:'short_example',style_version:1,
content_refs:[{content_revision_id,block_ids:string[],equation_ids:string[]}],
plan:{version:2,goal,prerequisites:string[],glossary:[{term,meaning}],
claims:[{id,text,kind:'source_supported'|'derived'|'illustrative'|'unresolved',
content_revision_ids:number[],review:'accepted'|'pending'}]},
scenes:[{id,title,model:{kind:'timing_interval'|'quadratic_derivative',version:1,inputs:{}},
assumptions:string[],object_ids:string[],equation_ids:string[]}],
segments:[{id,scene_id,text,claim_ids:string[],equation_ids:string[],
visual:{focus:string,reveal:string[],transition_seconds:number},
pronunciations:[{term,spoken}],review:'accepted'|'pending'}],
practice:[{id,segment_id,question,answer,hints:string[],hidden_objects:string[]}],
bindings:[{content_revision_id,block_id,segment_id}]}`.

Timing inputs integer picoseconds: `edge_ps,setup_ps,hold_ps,valid_from_ps,valid_until_ps`,
each 0..1_000_000_000; valid_until>=valid_from and edge>=setup. Required interval
[edge-setup,edge+hold], margins [required_start-valid_from,valid_until-required_end].
Pass includes equality. Quadratic derivative inputs `{a,b,c,x,h}` bounded finite
numbers; h nonzero, model computes f(x), secant and derivative 2*a*x+b.
Time is seconds and never reused as domain time.

Manifest `{version:1,definition_hash,duration_seconds,audio_url,captions_url,
transcript_url,segments:[{id,scene_id,start_seconds,end_seconds,text,visual}],
practice:[{...definitionPractice,time_seconds}],asset_hashes:{},alignment,review:{...}}`.
Compiled segment audio boundaries are authoritative, with no character timing.
Guided visual evaluator selects half-open segment [start,end), final time maps
to final state, transitions depend only on time within segment.

GET/POST `/api/lessons/{id}/live-draft/`: GET draft or null; POST
`{base_version:number|null,definition}` saves editable draft and increments version.
POST `/api/lessons/{id}/live-validate/`: `{definition}` returns `{valid,issues}`.
POST `/api/lessons/{id}/live-compile/`: `{draft_version}` returns `{job}`.
GET `/api/live-revisions/{id}/`: returns `{id,lesson,format,live_definition,live_manifest,...}`.
POST `/api/live-revisions/{id}/export/`: returns `{job}`.
GET/PUT `/api/live-revisions/{id}/session/`: `{time_seconds,practice_enabled}`.
POST `/api/live-revisions/{id}/attempts/`: `{practice_id,action:'attempt'|'hint'|'reveal'|'skip',response:string}`.

Tutor context extends old shape with `version:1,overrides:{},exploration_segment_id?:string`;
IDs and model results are validated/reconstructed server-side. Client never submits
authoritative source bindings/results. Content refs come from saved definition.

Frontend new modules belong under `src/study/`. Main App integration is coordinator-owned.
Backend content modules `content.py/content_views.py/content_models.py/test_content.py`
and migration 0006; live modules `live.py/live_views.py/live_models.py/test_live.py`
and migration 0007. Coordinator owns models.py imports, Revision field changes,
urls.py, jobs.py, serializers.py, views.py integration, exporter, fixtures and docs.
