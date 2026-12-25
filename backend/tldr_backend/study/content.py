"""Structured source notes: validation, revisioning, extraction and safe export."""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import zipfile
from collections import defaultdict
from pathlib import Path, PurePosixPath

from django.db import transaction
from django.db import connection

from .content_models import ContentRevision, ContentSearchProjection
from .models import Page, Region, Source
from .retrieval import query_tokens


DOCUMENT_VERSION = 1
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
MAX_BLOCKS = 1000
MAX_TEXT = 50_000
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._:-]{0,79}$")
HTML_RE = re.compile(r"(?:</?[A-Za-z][^>]*>|<!--|<!DOCTYPE\b)", re.IGNORECASE)
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
COMMAND_RE = re.compile(r"\\([A-Za-z]+|.)")
ENV_RE = re.compile(r"\\(?:begin|end)\s*\{([^{}]+)\}")
PLACEHOLDER_RE = re.compile(r"\{\{([A-Za-z][A-Za-z0-9._:-]{0,79})\}\}")

ALLOWED_LATEX_COMMANDS = {
    "begin", "end", "frac", "dfrac", "tfrac", "sqrt", "vec", "hat", "widehat",
    "bar", "overline", "underline", "dot", "ddot", "mathbf", "mathrm", "mathit",
    "mathsf", "mathtt", "mathcal", "mathbb", "text", "operatorname", "left", "right",
    "big", "Big", "bigg", "Bigg", "sum", "prod", "coprod", "int", "iint", "iiint",
    "oint", "lim", "min", "max", "inf", "sup", "log", "ln", "exp", "sin", "cos",
    "tan", "sec", "csc", "cot", "sinh", "cosh", "tanh", "det", "gcd", "mod", "bmod",
    "pmod", "infty", "partial", "nabla", "prime", "ell", "hbar", "Re", "Im",
    "alpha", "beta", "gamma", "delta", "epsilon", "varepsilon", "zeta", "eta", "theta",
    "vartheta", "iota", "kappa", "lambda", "mu", "nu", "xi", "pi", "varpi", "rho",
    "varrho", "sigma", "varsigma", "tau", "upsilon", "phi", "varphi", "chi", "psi",
    "omega", "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Upsilon",
    "Phi", "Psi", "Omega", "pm", "mp", "times", "div", "cdot", "ast", "star", "circ",
    "bullet", "oplus", "otimes", "cap", "cup", "setminus", "wedge", "vee", "le", "leq",
    "ge", "geq", "ne", "neq", "approx", "sim", "simeq", "equiv", "cong", "propto",
    "ll", "gg", "in", "notin", "ni", "subset", "subseteq", "supset", "supseteq",
    "parallel", "perp", "mid", "nmid", "to", "mapsto", "rightarrow", "leftarrow",
    "leftrightarrow", "Rightarrow", "Leftarrow", "Leftrightarrow", "uparrow", "downarrow",
    "forall", "exists", "neg", "land", "lor", "implies", "iff", "therefore", "because",
    "ldots", "cdots", "vdots", "ddots", "quad", "qquad", "!", ",", ";", ":", " ",
}
ALLOWED_LATEX_ENVIRONMENTS = {
    "matrix", "pmatrix", "bmatrix", "Bmatrix", "vmatrix", "Vmatrix", "cases", "aligned",
    "gathered", "split",
}
PROVENANCE_VALUES = {"embedded", "ocr", "manual", "generated"}
REVIEW_VALUES = {"pending", "accepted", "uncertain"}
BLOCK_KINDS = {"heading", "paragraph", "equation", "list", "table", "figure", "derivation"}
BASE_FIELDS = {"id", "kind", "page_id", "region_id", "raw", "provenance", "review", "issues", "bbox"}
KIND_FIELDS = {
    "heading": ({"text", "level"}, set()),
    "paragraph": ({"text"}, {"inline_math"}),
    "equation": ({"latex"}, {"label"}),
    "list": ({"items"}, set()),
    "table": ({"headers", "rows"}, set()),
    "figure": ({"caption"}, set()),
    "derivation": ({"steps"}, set()),
}


class ContentShapeError(ValueError):
    def __init__(self, errors):
        self.errors = errors if isinstance(errors, list) else [str(errors)]
        super().__init__("; ".join(self.errors))


class ContentRevisionConflict(ValueError):
    pass


class ContentExportError(ValueError):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("; ".join(errors))


def _json_copy(value):
    try:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ContentShapeError("Document must contain finite JSON values only.") from exc
    size = len(encoded.encode("utf-8"))
    if size > MAX_DOCUMENT_BYTES:
        raise ContentShapeError(f"Document must be at most {MAX_DOCUMENT_BYTES} bytes.")
    return json.loads(encoded)


def _plain_text(value, field, *, limit=MAX_TEXT, allow_empty=False):
    if not isinstance(value, str) or len(value) > limit or (not allow_empty and not value.strip()):
        qualifier = "zero" if allow_empty else "one"
        raise ContentShapeError(f"{field} must contain {qualifier} to {limit} characters.")
    if CONTROL_RE.search(value):
        raise ContentShapeError(f"{field} contains control characters.")
    if HTML_RE.search(value):
        raise ContentShapeError(f"{field} must be plain text, not HTML.")
    return value


def validate_latex(value, field="latex"):
    value = _plain_text(value, field, limit=12_000)
    if "^^" in value:
        raise ContentShapeError(f"{field} cannot use TeX character-code notation.")
    if "$" in value or "%" in value or "\x00" in value:
        raise ContentShapeError(f"{field} must be bare LaTeX without delimiters or comments.")
    if len(COMMAND_RE.findall(value)) > 500:
        raise ContentShapeError(f"{field} contains too many commands.")
    commands = [name for name in COMMAND_RE.findall(value) if name.isalpha()]
    unsupported = sorted(set(commands) - ALLOWED_LATEX_COMMANDS)
    if unsupported:
        raise ContentShapeError(f"{field} uses unsupported commands: {', '.join(unsupported)}.")
    environments = ENV_RE.findall(value)
    unsupported_envs = sorted(set(environments) - ALLOWED_LATEX_ENVIRONMENTS)
    if unsupported_envs:
        raise ContentShapeError(f"{field} uses unsupported environments: {', '.join(unsupported_envs)}.")
    stack = []
    escaped = False
    for char in value:
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
        elif char == "{":
            stack.append(char)
            if len(stack) > 30:
                raise ContentShapeError(f"{field} exceeds the nesting limit.")
        elif char == "}":
            if not stack:
                raise ContentShapeError(f"{field} has unbalanced braces.")
            stack.pop()
    if stack:
        raise ContentShapeError(f"{field} has unbalanced braces.")
    begins = [env for marker, env in re.findall(r"\\(begin|end)\s*\{([^{}]+)\}", value) if marker == "begin"]
    ends = [env for marker, env in re.findall(r"\\(begin|end)\s*\{([^{}]+)\}", value) if marker == "end"]
    if begins != ends:
        raise ContentShapeError(f"{field} has mismatched environments.")
    return value


def _positive_id(value, field):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ContentShapeError(f"{field} must be a positive integer.")
    return value


def _stable_id(value, field):
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        raise ContentShapeError(f"{field} must be a stable identifier of at most 80 characters.")
    return value


def _bbox(value, field):
    if not isinstance(value, list) or len(value) != 4:
        raise ContentShapeError(f"{field} must be [x,y,width,height].")
    if any(isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item) for item in value):
        raise ContentShapeError(f"{field} must contain finite numbers.")
    x, y, width, height = value
    if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > 1 or y + height > 1:
        raise ContentShapeError(f"{field} must be a positive normalized rectangle.")
    return value


def _validate_inline_math(value, block_id, paragraph_text):
    if not isinstance(value, list) or len(value) > 100:
        raise ContentShapeError(f"Block {block_id} inline_math must be a list of at most 100 equations.")
    result = []
    ids = set()
    for index, item in enumerate(value):
        if not isinstance(item, dict) or set(item) != {"id", "latex"}:
            raise ContentShapeError(f"Block {block_id} inline_math[{index}] has invalid fields.")
        equation_id = _stable_id(item["id"], f"Block {block_id} inline math id")
        if equation_id in ids:
            raise ContentShapeError(f"Block {block_id} repeats inline math id {equation_id}.")
        ids.add(equation_id)
        result.append({"id": equation_id, "latex": validate_latex(item["latex"], f"Block {block_id} inline math {equation_id}")})
    placeholders = PLACEHOLDER_RE.findall(paragraph_text)
    if len(placeholders) != len(set(placeholders)) or set(placeholders) != ids:
        raise ContentShapeError(f"Block {block_id} placeholders must match inline_math ids exactly once.")
    return result


def _validate_block(block, source, page_ids, regions, previous):
    if not isinstance(block, dict):
        raise ContentShapeError("Every block must be an object.")
    block_id = _stable_id(block.get("id"), "Block id")
    kind = block.get("kind")
    if kind not in BLOCK_KINDS:
        raise ContentShapeError(f"Block {block_id} has an unsupported kind.")
    required, optional = KIND_FIELDS[kind]
    allowed = BASE_FIELDS | required | optional
    unknown = set(block) - allowed
    missing = (BASE_FIELDS - {"region_id", "bbox"} | required) - set(block)
    if unknown or missing:
        raise ContentShapeError(f"Block {block_id} fields are invalid; missing={sorted(missing)}, unknown={sorted(unknown)}.")
    page_id = _positive_id(block["page_id"], f"Block {block_id} page_id")
    if page_id not in page_ids:
        raise ContentShapeError(f"Block {block_id} page does not belong to source {source.id}.")
    region_id = block.get("region_id")
    if region_id is not None:
        region_id = _positive_id(region_id, f"Block {block_id} region_id")
        if regions.get(region_id) != page_id:
            raise ContentShapeError(f"Block {block_id} region does not belong to its page.")
    if previous:
        if previous.get("kind") != kind or previous.get("page_id") != page_id or previous.get("region_id") != region_id:
            raise ContentShapeError(f"Block id {block_id} cannot be rebound to a different kind or source location.")
    raw = block["raw"]
    if not isinstance(raw, str) or len(raw) > MAX_TEXT or CONTROL_RE.search(raw):
        raise ContentShapeError(f"Block {block_id} raw must be source text of at most {MAX_TEXT} characters.")
    provenance = block["provenance"]
    review = block["review"]
    if provenance not in PROVENANCE_VALUES:
        raise ContentShapeError(f"Block {block_id} has invalid provenance.")
    if review not in REVIEW_VALUES:
        raise ContentShapeError(f"Block {block_id} has invalid review status.")
    issues = block["issues"]
    if not isinstance(issues, list) or len(issues) > 50:
        raise ContentShapeError(f"Block {block_id} issues must be a list of at most 50 strings.")
    issues = [_plain_text(item, f"Block {block_id} issue", limit=1000) for item in issues]
    if review == "accepted" and issues:
        raise ContentShapeError(f"Block {block_id} cannot be accepted while it has review issues.")
    result = {
        "id": block_id, "kind": kind, "page_id": page_id, "raw": raw,
        "provenance": provenance, "review": review, "issues": issues,
    }
    if region_id is not None:
        result["region_id"] = region_id
    if "bbox" in block:
        result["bbox"] = _bbox(block["bbox"], f"Block {block_id} bbox")
    if kind == "heading":
        result["text"] = _plain_text(block["text"], f"Block {block_id} text")
        level = block["level"]
        if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 6:
            raise ContentShapeError(f"Block {block_id} level must be between 1 and 6.")
        result["level"] = level
    elif kind == "paragraph":
        result["text"] = _plain_text(block["text"], f"Block {block_id} text")
        inline = block.get("inline_math", [])
        if inline or PLACEHOLDER_RE.search(result["text"]):
            result["inline_math"] = _validate_inline_math(inline, block_id, result["text"])
    elif kind == "equation":
        result["latex"] = validate_latex(block["latex"], f"Block {block_id} latex")
        if "label" in block:
            result["label"] = _plain_text(block["label"], f"Block {block_id} label", limit=200, allow_empty=True)
    elif kind == "list":
        items = block["items"]
        if not isinstance(items, list) or not 1 <= len(items) <= 200:
            raise ContentShapeError(f"Block {block_id} items must contain 1 to 200 strings.")
        result["items"] = [_plain_text(item, f"Block {block_id} item") for item in items]
    elif kind == "table":
        headers, rows = block["headers"], block["rows"]
        if not isinstance(headers, list) or not 1 <= len(headers) <= 20:
            raise ContentShapeError(f"Block {block_id} headers must contain 1 to 20 strings.")
        result["headers"] = [_plain_text(item, f"Block {block_id} header", limit=500) for item in headers]
        if not isinstance(rows, list) or len(rows) > 500:
            raise ContentShapeError(f"Block {block_id} rows must be a list of at most 500 rows.")
        result["rows"] = []
        for row_index, row in enumerate(rows):
            if not isinstance(row, list) or len(row) != len(headers):
                raise ContentShapeError(f"Block {block_id} row {row_index} must match the header width.")
            result["rows"].append([_plain_text(cell, f"Block {block_id} cell", limit=2000, allow_empty=True) for cell in row])
    elif kind == "figure":
        result["caption"] = _plain_text(block["caption"], f"Block {block_id} caption", allow_empty=True)
    elif kind == "derivation":
        steps = block["steps"]
        if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
            raise ContentShapeError(f"Block {block_id} steps must contain 1 to 100 steps.")
        result["steps"] = []
        step_ids = set()
        for index, step in enumerate(steps):
            if not isinstance(step, dict) or set(step) != {"id", "latex", "text"}:
                raise ContentShapeError(f"Block {block_id} step {index} has invalid fields.")
            step_id = _stable_id(step["id"], f"Block {block_id} step id")
            if step_id in step_ids:
                raise ContentShapeError(f"Block {block_id} repeats step id {step_id}.")
            step_ids.add(step_id)
            result["steps"].append({
                "id": step_id,
                "latex": validate_latex(step["latex"], f"Block {block_id} step {step_id} latex"),
                "text": _plain_text(step["text"], f"Block {block_id} step {step_id} text", allow_empty=True),
            })
    return result


def validate_document(document, source, base_document=None):
    document = _json_copy(document)
    if not isinstance(document, dict) or set(document) != {"version", "title", "blocks"}:
        raise ContentShapeError("Document fields must be exactly version, title and blocks.")
    if document["version"] != DOCUMENT_VERSION:
        raise ContentShapeError(f"Document version must be {DOCUMENT_VERSION}.")
    title = _plain_text(document["title"], "Document title", limit=300)
    blocks = document["blocks"]
    if not isinstance(blocks, list) or len(blocks) > MAX_BLOCKS:
        raise ContentShapeError(f"Document blocks must be a list of at most {MAX_BLOCKS} blocks.")
    pages = list(Page.objects.filter(source=source).values_list("id", flat=True))
    page_ids = set(pages)
    regions = dict(Region.objects.filter(page_id__in=pages).values_list("id", "page_id"))
    historical_blocks = [block for block in (base_document or {}).get("blocks", []) if isinstance(block, dict)]
    old_by_id = {}
    for block in historical_blocks:
        old_by_id.setdefault(block.get("id"), block)
    validated, ids = [], set()
    for block in blocks:
        candidate = _validate_block(block, source, page_ids, regions, old_by_id.get(block.get("id")))
        if candidate["id"] in ids:
            raise ContentShapeError(f"Document repeats block id {candidate['id']}.")
        ids.add(candidate["id"])
        validated.append(candidate)
    historical_owners = _identity_owners(historical_blocks, historical=True)
    _identity_owners(validated, historical_owners=historical_owners)
    return {"version": DOCUMENT_VERSION, "title": title, "blocks": validated}


def _identity_owners(blocks, *, historical=False, historical_owners=None):
    """Keep block/equation/step identities globally unique and parent-stable."""
    owners = {}
    historical_owners = historical_owners or {}

    def register(identity, owner):
        if identity in owners:
            if historical and owners[identity] == owner:
                return
            raise ContentShapeError(f"Identity {identity} is used more than once in the document lineage.")
        previous = historical_owners.get(identity)
        if previous is not None and previous != owner:
            raise ContentShapeError(f"Identity {identity} cannot be moved from {previous[1]} to {owner[1]}.")
        owners[identity] = owner

    for block in blocks:
        if not isinstance(block, dict) or not isinstance(block.get("id"), str):
            continue
        block_id = block["id"]
        register(block_id, ("block", block_id))
        for equation in block.get("inline_math", []):
            if isinstance(equation, dict) and isinstance(equation.get("id"), str):
                register(equation["id"], ("inline_math", block_id))
        for step in block.get("steps", []):
            if isinstance(step, dict) and isinstance(step.get("id"), str):
                register(step["id"], ("derivation_step", block_id))
    return owners


def _asset_digest(field):
    if not field:
        return ""
    digest = hashlib.sha256()
    try:
        field.open("rb")
        for chunk in iter(lambda: field.read(1024 * 1024), b""):
            digest.update(chunk)
    except (FileNotFoundError, OSError, ValueError):
        return ""
    finally:
        try:
            field.close()
        except (OSError, ValueError):
            pass
    return digest.hexdigest()


def current_source_digest(source):
    digest = _asset_digest(source.original)
    if digest:
        return digest
    hasher = hashlib.sha256()
    hasher.update(f"source:{source.pk}:{source.kind}\n".encode())
    for page in source.pages.order_by("number", "id"):
        hasher.update(f"page:{page.id}:{page.number}:".encode())
        hasher.update(page.original_text.encode("utf-8"))
        hasher.update(b"\n")
    return hasher.hexdigest()


def source_provenance(source, document, source_digest=None):
    source_digest = source_digest or current_source_digest(source)
    page_ids = {block["page_id"] for block in document["blocks"]}
    pages = {page.id: page for page in Page.objects.filter(source=source, id__in=page_ids)}
    region_ids = {block.get("region_id") for block in document["blocks"] if block.get("region_id")}
    regions = {region.id: region for region in Region.objects.filter(id__in=region_ids)}
    page_details = {}
    for page_id in sorted(page_ids):
        page = pages[page_id]
        page_details[page_id] = {
            "page_id": page.id,
            "number": page.number,
            "original_text_sha256": hashlib.sha256(page.original_text.encode("utf-8")).hexdigest(),
            "image_sha256": _asset_digest(page.image),
            "width": page.width,
            "height": page.height,
        }
    bindings = []
    for block in document["blocks"]:
        binding = {
            "block_id": block["id"],
            "page_id": block["page_id"],
            "page_number": pages[block["page_id"]].number,
            "raw_sha256": hashlib.sha256(block["raw"].encode("utf-8")).hexdigest(),
        }
        if block.get("region_id"):
            region = regions[block["region_id"]]
            binding["region_id"] = region.id
            binding["region_bbox"] = [region.x, region.y, region.width, region.height]
            binding["region_text_sha256"] = hashlib.sha256(region.text.encode("utf-8")).hexdigest()
        if "bbox" in block:
            binding["bbox"] = block["bbox"]
        bindings.append(binding)
    return {
        "version": 1,
        "source_id": source.id,
        "source_kind": source.kind,
        "source_digest": source_digest,
        "original_name": Path(source.original.name).name if source.original else "",
        "pages": [page_details[key] for key in sorted(page_details)],
        "bindings": bindings,
    }


def verify_source_provenance(revision):
    errors = []
    provenance = revision.source_provenance
    if not isinstance(provenance, dict) or provenance.get("source_id") != revision.source_id:
        return ["Revision source provenance is missing or invalid."]
    if current_source_digest(revision.source) != revision.source_digest:
        errors.append("Original source bytes changed after this revision was created.")
    pages = {page.id: page for page in Page.objects.filter(source=revision.source)}
    for snapshot in provenance.get("pages", []):
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("page_id"), int):
            errors.append("Revision contains an invalid source-page snapshot.")
            continue
        page = pages.get(snapshot["page_id"])
        if not page:
            errors.append(f"Source page {snapshot['page_id']} is missing.")
            continue
        text_digest = hashlib.sha256(page.original_text.encode("utf-8")).hexdigest()
        if text_digest != snapshot.get("original_text_sha256"):
            errors.append(f"Original extraction for source page {page.id} changed.")
        if _asset_digest(page.image) != snapshot.get("image_sha256", ""):
            errors.append(f"Source image for page {page.id} changed.")
        if page.width != snapshot.get("width") or page.height != snapshot.get("height"):
            errors.append(f"Source image dimensions for page {page.id} changed.")
        if page.number != snapshot.get("number"):
            errors.append(f"Source page {page.id} changed page order.")
    revision_document = revision.document if isinstance(revision.document, dict) else {}
    blocks = {
        block.get("id"): block
        for block in revision_document.get("blocks", [])
        if isinstance(block, dict) and isinstance(block.get("id"), str)
    }
    bindings = provenance.get("bindings")
    if not isinstance(bindings, list):
        errors.append("Revision source bindings are missing or invalid.")
        bindings = []
    seen = set()
    region_ids = {
        binding.get("region_id") for binding in bindings
        if isinstance(binding, dict) and isinstance(binding.get("region_id"), int)
    }
    regions = {region.id: region for region in Region.objects.filter(id__in=region_ids).select_related("page")}
    for binding in bindings:
        if not isinstance(binding, dict) or not isinstance(binding.get("block_id"), str):
            errors.append("Revision contains an invalid block binding.")
            continue
        block_id = binding["block_id"]
        if block_id in seen:
            errors.append(f"Revision repeats source binding for block {block_id}.")
            continue
        seen.add(block_id)
        block = blocks.get(block_id)
        if not block:
            errors.append(f"Source binding refers to missing block {block_id}.")
            continue
        if binding.get("page_id") != block.get("page_id"):
            errors.append(f"Source page binding for block {block_id} changed.")
        page = pages.get(block.get("page_id"))
        if not page or binding.get("page_number") != page.number:
            errors.append(f"Source page number binding for block {block_id} changed.")
        raw_value = block.get("raw")
        raw_digest = hashlib.sha256(raw_value.encode("utf-8")).hexdigest() if isinstance(raw_value, str) else None
        if binding.get("raw_sha256") != raw_digest:
            errors.append(f"Raw extraction binding for block {block_id} changed.")
        if binding.get("bbox") != block.get("bbox"):
            errors.append(f"Source crop binding for block {block_id} changed.")
        region_id = block.get("region_id")
        if binding.get("region_id") != region_id:
            errors.append(f"Source region binding for block {block_id} changed.")
        if region_id:
            region = regions.get(region_id)
            if not region or region.page_id != block.get("page_id"):
                errors.append(f"Source region for block {block_id} is missing or belongs to another page.")
            else:
                current_bbox = [region.x, region.y, region.width, region.height]
                if binding.get("region_bbox") != current_bbox:
                    errors.append(f"Source region geometry for block {block_id} changed.")
                text_digest = hashlib.sha256(region.text.encode("utf-8")).hexdigest()
                if binding.get("region_text_sha256") != text_digest:
                    errors.append(f"Source region text for block {block_id} changed.")
    for block_id in set(blocks) - seen:
        errors.append(f"Revision is missing source binding for block {block_id}.")
    return errors


def serialize_revision(revision):
    return {
        "id": revision.id,
        "source": revision.source_id,
        "number": revision.number,
        "source_digest": revision.source_digest,
        "source_provenance": revision.source_provenance,
        "document": revision.document,
        "accepted": revision.accepted,
        "parent": revision.parent_id,
        "created_at": revision.created_at.isoformat().replace("+00:00", "Z"),
    }


def _projection_text(block):
    if block["kind"] in {"heading", "paragraph"}:
        parts = [block["text"]]
        parts.extend(item["latex"] for item in block.get("inline_math", []))
    elif block["kind"] == "equation":
        parts = [block["latex"], block.get("label", "")]
    elif block["kind"] == "list":
        parts = block["items"]
    elif block["kind"] == "table":
        parts = block["headers"] + [cell for row in block["rows"] for cell in row]
    elif block["kind"] == "figure":
        parts = [block["caption"]]
    else:
        parts = [piece for step in block["steps"] for piece in (step["latex"], step["text"])]
    return re.sub(r"\s+", " ", " ".join(parts)).strip()[:100000]


def _replace_search_projection(revision):
    ContentSearchProjection.objects.filter(source=revision.source).delete()
    ContentSearchProjection.objects.bulk_create([
        ContentSearchProjection(
            revision=revision,
            source=revision.source,
            page_id=block["page_id"],
            region_id=block.get("region_id"),
            block_id=block["id"],
            kind=block["kind"],
            text=_projection_text(block),
        )
        for block in revision.document["blocks"]
        if block["review"] == "accepted" and not block["issues"]
    ])


def create_revision(source_id, base_revision_id, document, accept):
    if not isinstance(accept, bool):
        raise ContentShapeError("accept must be a boolean.")
    if base_revision_id is not None and (isinstance(base_revision_id, bool) or not isinstance(base_revision_id, int) or base_revision_id <= 0):
        raise ContentShapeError("base_revision_id must be a positive integer or null.")
    with transaction.atomic():
        source = Source.objects.select_for_update().filter(pk=source_id).first()
        if not source:
            raise Source.DoesNotExist()
        latest = ContentRevision.objects.filter(source=source).order_by("-number").first()
        expected = latest.id if latest else None
        if base_revision_id != expected:
            raise ContentRevisionConflict(f"Content changed; latest revision is {expected}.")
        # IDs keep their source binding even when omitted in an intervening edit.
        lineage = []
        for snapshot in ContentRevision.objects.filter(source=source).order_by('number').values_list('document', flat=True):
            for block in snapshot.get('blocks', []):
                lineage.append(block)
        validated = validate_document(document, source, {'blocks': lineage})
        digest = current_source_digest(source)
        provenance = source_provenance(source, validated, digest)
        revision = ContentRevision.objects.create(
            source=source,
            number=(latest.number + 1 if latest else 1),
            source_digest=digest,
            source_provenance=provenance,
            document=validated,
            accepted=accept,
            parent=latest,
        )
        if accept:
            _replace_search_projection(revision)
        return revision


def search_accepted_content(course_id, query, limit=20):
    """Search latest accepted corrections without treating them as raw quotations."""
    tokens = [token for token in query_tokens(query) if len(token) > 1][:12]
    if not tokens:
        return []
    query_expression = " OR ".join('"' + token.replace('"', '') + '"' for token in tokens)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT rowid FROM study_content_fts WHERE study_content_fts MATCH %s AND course=%s ORDER BY rank LIMIT %s",
            [query_expression, course_id, max(1, min(limit, 100))],
        )
        ranked_ids = [row[0] for row in cursor.fetchall()]
    by_id = {
        row.id: row
        for row in ContentSearchProjection.objects.filter(id__in=ranked_ids).select_related("revision", "source", "page")
    }
    rows = [by_id[row_id] for row_id in ranked_ids if row_id in by_id]
    return [{
        "content_revision_id": row.revision_id,
        "source_id": row.source_id,
        "page_id": row.page_id,
        "region_id": row.region_id,
        "block_id": row.block_id,
        "kind": row.kind,
        "text": row.text,
        "quotation": False,
    } for row in rows]


def _accepted_representation(block):
    """Return persisted accepted fields, without presenting them as source quotation."""
    if block["kind"] == "heading":
        return block["text"]
    if block["kind"] == "paragraph":
        inline = {item["id"]: item["latex"] for item in block.get("inline_math", [])}
        return PLACEHOLDER_RE.sub(lambda match: r"\(" + inline[match.group(1)] + r"\)", block["text"])
    if block["kind"] == "equation":
        return block["latex"]
    if block["kind"] == "list":
        return "\n".join(block["items"])
    if block["kind"] == "table":
        return "\n".join("\t".join(row) for row in [block["headers"], *block["rows"]])
    if block["kind"] == "figure":
        return block["caption"]
    return "\n".join(
        step["latex"] + (("\n" + step["text"]) if step["text"] else "")
        for step in block["steps"]
    )


def retrieve_content(course_id, question, limit=4):
    """Retrieve accepted transcriptions, visibly distinct from exact raw quotations."""
    tokens = [token.casefold() for token in query_tokens(question) if len(token) > 1]
    if not tokens:
        return []
    query_expression = " OR ".join('"' + token.replace('"', '') + '"' for token in tokens)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT rowid FROM study_content_fts WHERE study_content_fts MATCH %s AND course=%s ORDER BY rank LIMIT %s",
            [query_expression, course_id, max(1, min(limit, 20))],
        )
        ranked_ids = [row[0] for row in cursor.fetchall()]
    by_id = {
        row.id: row
        for row in ContentSearchProjection.objects.filter(id__in=ranked_ids).select_related("revision", "source", "page")
    }
    ranked = [by_id[row_id] for row_id in ranked_ids if row_id in by_id]
    evidence = []
    for row in ranked:
        block = next(
            (item for item in row.revision.document.get("blocks", []) if item.get("id") == row.block_id),
            None,
        )
        if not block:
            continue
        item = {
            "id": f"c{row.revision_id}:{row.block_id}",
            "page_id": row.page_id,
            "source_id": row.source_id,
            "source_title": row.source.title,
            "page_number": row.page.number if row.page else None,
            "text": _accepted_representation(block),
            "content_revision_id": row.revision_id,
            "block_id": row.block_id,
            "provenance": "accepted_transcription",
            "quotation": False,
        }
        if row.region_id:
            item["region_id"] = row.region_id
        evidence.append(item)
    return evidence


UNICODE_LATEX = {
    "≤": r"\leq ", "≥": r"\geq ", "≠": r"\neq ", "≈": r"\approx ", "→": r"\to ",
    "∞": r"\infty ", "×": r"\times ", "·": r"\cdot ", "±": r"\pm ", "∑": r"\sum ",
    "∫": r"\int ", "√": r"\sqrt{}", "α": r"\alpha ", "β": r"\beta ", "γ": r"\gamma ",
    "δ": r"\delta ", "θ": r"\theta ", "λ": r"\lambda ", "μ": r"\mu ", "π": r"\pi ",
    "σ": r"\sigma ", "φ": r"\phi ", "ω": r"\omega ", "Δ": r"\Delta ", "Σ": r"\Sigma ",
}
SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")


def _inferred_latex(text):
    result = text.strip()
    for symbol, latex in UNICODE_LATEX.items():
        result = result.replace(symbol, latex)
    result = re.sub(r"([A-Za-z0-9})\]])([⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)", lambda match: match.group(1) + "^{" + match.group(2).translate(SUPERSCRIPTS) + "}", result)
    result = result.replace("−", "-").replace("–", "-")
    return re.sub(r"\s+", " ", result).strip()


def _looks_like_equation(line):
    text = line.strip()
    if not 2 <= len(text) <= 240 or "http" in text.lower():
        return False
    has_relation = bool(re.search(r"(?:=|≤|≥|≠|≈|→|\\(?:leq|geq|neq|approx|to)\b)", text))
    has_math_atom = bool(re.search(r"[A-Za-z0-9α-ωΑ-Ω∑∫√]", text))
    words = re.findall(r"[A-Za-z]{3,}", text)
    return has_relation and has_math_atom and len(words) <= 10 and not re.search(r"[.!?]\s+[A-Z]", text)


LIST_ITEM_RE = re.compile(r"^(?:[-*+\u2022\u25e6\u25aa]\s+|\d+[.)]\s+)")
NUMBERED_HEADING_RE = re.compile(r"(\d+(?:\.\d+)+)\.?\s+[A-Z].*")
NAMED_HEADING_RE = re.compile(r"(?:Chapter|Section|Lecture|Unit|Module|Part|Appendix|Slide)\s+[A-Z0-9]+(?:\.\d+)*\s*[:.\u2013\u2014-]\s*\S.*")


def _heading_level(line):
    """Recognize Markdown, numbered, named and all-capitals headings in extracted text."""
    markdown = re.fullmatch(r"(#{1,6})\s+(.+)", line)
    if markdown:
        return len(markdown.group(1)), markdown.group(2)
    if len(line) > 100 or len(line.split()) > 12:
        return None
    if NAMED_HEADING_RE.fullmatch(line) and not line.endswith((".", ",", ";")):
        return 1, line
    numbered = NUMBERED_HEADING_RE.fullmatch(line)
    if numbered and not line.endswith((".", ",", ";", ":")):
        return min(6, numbered.group(1).count(".") + 1), line
    if line.upper() == line and any(char.isalpha() for char in line):
        return 2, line
    return None


def _coordinate_for(raw, regions):
    normalized = re.sub(r"\s+", " ", raw).strip()
    if not normalized:
        return {}
    for region in regions:
        region_text = re.sub(r"\s+", " ", region.text).strip()
        if normalized in region_text or (len(region_text) >= 8 and region_text in normalized):
            return {"region_id": region.id, "bbox": [region.x, region.y, region.width, region.height]}
    return {}


def _inline_paragraph(text, block_id):
    inline = []
    pattern = re.compile(r"(?<!\\)\$(?!\$)(.+?)(?<!\\)\$|\\\((.+?)\\\)")
    pieces, cursor = [], 0
    for index, match in enumerate(pattern.finditer(text), 1):
        pieces.append(text[cursor:match.start()])
        equation_id = f"{block_id}-eq{index}"
        latex = match.group(1) if match.group(1) is not None else match.group(2)
        try:
            latex = validate_latex(latex, equation_id)
        except ContentShapeError:
            pieces.append(match.group(0))
        else:
            pieces.append("{{" + equation_id + "}}")
            inline.append({"id": equation_id, "latex": latex})
        cursor = match.end()
    pieces.append(text[cursor:])
    return "".join(pieces), inline


def propose_extraction(source):
    """Build a reviewable proposal from preserved local extraction; never persist it."""
    blocks, warnings = [], []
    sequence = 0

    def page_provenance(page):
        metadata = getattr(page, "extraction_metadata", None)
        method = getattr(metadata, "method", "unknown")
        if method == "ocr":
            return "ocr", []
        if method in {"embedded", "source_text", "web_text"}:
            return "embedded", []
        return "generated", ["Legacy page extraction provenance is unknown; compare this block with the preserved original before accepting it."]

    def add(page, kind, raw, fields, review="pending", issues=None):
        nonlocal sequence
        sequence += 1
        provenance, provenance_issues = page_provenance(page)
        combined_issues = [*(issues or []), *provenance_issues]
        if provenance_issues and review == "pending":
            review = "uncertain"
        block_id = f"p{page.id}-b{sequence}"
        block = {
            "id": block_id, "kind": kind, "page_id": page.id, "raw": raw,
            "provenance": provenance, "review": review, "issues": combined_issues,
            **_coordinate_for(raw, list(page.regions.all())), **fields,
        }
        blocks.append(block)
        return block

    for page in source.pages.select_related("extraction_metadata").prefetch_related("regions").order_by("number", "id"):
        raw_text = page.original_text if page.original_text != "" else page.text
        lines = raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        wrap_width = max((len(item.strip()) for item in lines), default=0)
        index, paragraph = 0, []

        def flush_paragraph():
            nonlocal paragraph
            if not paragraph:
                return
            raw = "\n".join(paragraph).strip()
            paragraph = []
            if not raw:
                return
            block_id = f"p{page.id}-b{sequence + 1}"
            text, inline = _inline_paragraph(re.sub(r"\s*\n\s*", " ", raw), block_id)
            fields = {"text": text}
            if inline:
                fields["inline_math"] = inline
            add(page, "paragraph", raw, fields)

        while index < len(lines):
            line = lines[index].strip()
            if not line:
                flush_paragraph(); index += 1; continue
            display = re.fullmatch(r"(?:\$\$(.+)\$\$|\\\[(.+)\\\])", line)
            if display:
                flush_paragraph()
                latex = display.group(1) or display.group(2)
                try:
                    latex = validate_latex(latex, f"page {page.number} display equation")
                except ContentShapeError as exc:
                    add(page, "paragraph", line, {"text": line}, "uncertain", [str(exc)])
                else:
                    add(page, "equation", line, {"latex": latex, "label": ""})
                index += 1; continue
            if _looks_like_equation(line):
                flush_paragraph()
                equation_lines = [line]
                lookahead = index + 1
                while lookahead < len(lines) and _looks_like_equation(lines[lookahead].strip()) and len(equation_lines) < 30:
                    equation_lines.append(lines[lookahead].strip()); lookahead += 1
                issue = "Equation transcription was inferred from extracted text; compare every symbol and bound with the original source."
                converted = [_inferred_latex(item) for item in equation_lines]
                valid = []
                try:
                    valid = [validate_latex(item, f"page {page.number} inferred equation") for item in converted]
                except ContentShapeError as exc:
                    add(page, "paragraph", "\n".join(equation_lines), {"text": " ".join(equation_lines)}, "uncertain", [issue, str(exc)])
                else:
                    if len(valid) == 1:
                        add(page, "equation", line, {"latex": valid[0], "label": ""}, "uncertain", [issue])
                    else:
                        prospective_id = f"p{page.id}-b{sequence + 1}"
                        steps = [{"id": f"{prospective_id}-s{i}", "latex": latex, "text": ""} for i, latex in enumerate(valid, 1)]
                        add(page, "derivation", "\n".join(equation_lines), {"steps": steps}, "uncertain", [issue])
                index = lookahead; continue
            heading = _heading_level(line)
            if heading:
                flush_paragraph()
                add(page, "heading", line, {"text": heading[1], "level": heading[0]})
                index += 1; continue
            if LIST_ITEM_RE.match(line):
                flush_paragraph(); items = []; raw_items = []
                while index < len(lines) and LIST_ITEM_RE.match(lines[index].strip()):
                    item = lines[index].strip(); raw_items.append(item)
                    items.append(LIST_ITEM_RE.sub("", item)); index += 1
                add(page, "list", "\n".join(raw_items), {"items": items}); continue
            if line.count("|") >= 2:
                flush_paragraph(); table_lines = []
                while index < len(lines) and lines[index].strip().count("|") >= 2:
                    table_lines.append(lines[index].strip()); index += 1
                cells = [[cell.strip() for cell in row.strip("|").split("|")] for row in table_lines]
                if len(cells) >= 2 and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells[1]):
                    cells.pop(1)
                if cells and all(len(row) == len(cells[0]) for row in cells):
                    add(page, "table", "\n".join(table_lines), {"headers": cells[0], "rows": cells[1:]})
                else:
                    add(page, "paragraph", "\n".join(table_lines), {"text": "\n".join(table_lines)}, "uncertain", ["Table columns could not be recovered reliably."])
                continue
            paragraph.append(line); index += 1
            # PDF text has no blank lines; a short line that ends a sentence closes its paragraph.
            if source.kind == "pdf" and line.endswith((".", "!", "?")) and len(line) < wrap_width * 0.75:
                flush_paragraph()
        flush_paragraph()
        if not raw_text.strip():
            warnings.append(f"Page {page.number} has no embedded or OCR text and needs manual extraction.")
    document = {"version": DOCUMENT_VERSION, "title": source.title, "blocks": blocks}
    document = validate_document(document, source)
    digest = current_source_digest(source)
    return {
        "document": document,
        "source_digest": digest,
        "source_provenance": source_provenance(source, document, digest),
        "warnings": warnings,
    }


def _tex_escape(value):
    replacements = {
        "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&",
        "#": r"\#", "_": r"\_", "%": r"\%", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    }
    return "".join(replacements.get(char, char) for char in value)


def _paragraph_tex(block):
    inline = {item["id"]: item["latex"] for item in block.get("inline_math", [])}
    pieces, cursor = [], 0
    for match in PLACEHOLDER_RE.finditer(block["text"]):
        pieces.append(_tex_escape(block["text"][cursor:match.start()]))
        pieces.append(r"\(" + inline[match.group(1)] + r"\)")
        cursor = match.end()
    pieces.append(_tex_escape(block["text"][cursor:]))
    return "".join(pieces)


def build_tex_zip(revision):
    try:
        document = validate_document(revision.document, revision.source)
    except ContentShapeError as exc:
        raise ContentExportError([f"Stored content is invalid: {error}" for error in exc.errors]) from exc
    errors, review_notes, assets, body = verify_source_provenance(revision), [], {}, []
    pages = {page.id: page for page in Page.objects.filter(source=revision.source, id__in={b["page_id"] for b in document["blocks"]})}
    regions = {region.id: region for region in Region.objects.filter(page_id__in=pages)}
    heading_commands = {1: "section", 2: "subsection", 3: "subsubsection", 4: "paragraph", 5: "subparagraph", 6: "subparagraph"}
    for block in document["blocks"]:
        if block["review"] != "accepted" or block["issues"]:
            review_notes.append(f"{block['id']}: review={block['review']}; issues={'; '.join(block['issues']) or 'none'}")
        kind = block["kind"]
        if kind == "heading":
            body.append(f"\\{heading_commands[block['level']]}{{{_tex_escape(block['text'])}}}")
        elif kind == "paragraph":
            body.append(_paragraph_tex(block) + "\n")
        elif kind == "equation":
            label = f"\\tag{{{_tex_escape(block['label'])}}}" if block.get("label") else ""
            body.append("\\[\n" + block["latex"] + label + "\n\\]")
        elif kind == "list":
            body.append("\\begin{itemize}\n" + "\n".join(f"\\item {_tex_escape(item)}" for item in block["items"]) + "\n\\end{itemize}")
        elif kind == "table":
            columns = "l" * len(block["headers"])
            rows = [" & ".join(_tex_escape(cell) for cell in block["headers"]) + r" \\ \hline"]
            rows.extend(" & ".join(_tex_escape(cell) for cell in row) + r" \\" for row in block["rows"])
            body.append(f"\\begin{{longtable}}{{{columns}}}\n" + "\n".join(rows) + "\n\\end{longtable}")
        elif kind == "derivation":
            for step in block["steps"]:
                body.append("\\[\n" + step["latex"] + "\n\\]")
                if step["text"]:
                    body.append(_tex_escape(step["text"]))
        elif kind == "figure":
            page = pages.get(block["page_id"])
            if not page or not page.image:
                errors.append(f"Block {block['id']} cannot export: its source page has no local image.")
                continue
            try:
                from PIL import Image
                page.image.open("rb")
                with Image.open(page.image) as image:
                    image = image.convert("RGB")
                    crop = block.get("bbox")
                    if not crop and block.get("region_id") in regions:
                        region = regions[block["region_id"]]
                        crop = [region.x, region.y, region.width, region.height]
                    if crop:
                        x, y, width, height = crop
                        left, top = int(x * image.width), int(y * image.height)
                        right, bottom = max(left + 1, int((x + width) * image.width)), max(top + 1, int((y + height) * image.height))
                        image = image.crop((left, top, right, bottom))
                    output = io.BytesIO(); image.save(output, format="PNG", optimize=False)
            except (OSError, ValueError) as exc:
                errors.append(f"Block {block['id']} cannot export: source image is unavailable ({exc}).")
                continue
            finally:
                try: page.image.close()
                except (OSError, ValueError, AttributeError): pass
            safe_name = hashlib.sha256(block["id"].encode("utf-8")).hexdigest()[:16]
            asset_name = str(PurePosixPath("figures") / f"figure-{safe_name}.png")
            assets[asset_name] = output.getvalue()
            body.append("\\begin{figure}[ht]\n\\centering\n" + f"\\includegraphics[width=\\linewidth]{{{asset_name}}}\n" + f"\\caption{{{_tex_escape(block['caption'])}}}\n\\end{{figure}}")
    if errors:
        raise ContentExportError(errors)
    main = "\n".join([
        r"\documentclass[11pt]{article}",
        r"\usepackage[margin=1in]{geometry}",
        r"\usepackage{amsmath,amssymb}",
        r"\usepackage{graphicx,longtable}",
        r"\setlength{\parskip}{0.7em}",
        r"\setlength{\parindent}{0pt}",
        r"\begin{document}",
        f"\\title{{{_tex_escape(document['title'])}}}",
        r"\date{}", r"\maketitle", *body, r"\end{document}", "",
    ])
    report = "\n".join([
        f"Content revision: {revision.id}",
        f"Source: {revision.source_id}",
        f"Source digest: {revision.source_digest}",
        "",
        "Review items included in this export:",
        *(review_notes or ["None"]),
        "",
        "The archive contains generated TeX and local source figure crops only. It does not execute TeX.",
    ])
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("main.tex", main.encode("utf-8"))
        archive.writestr("EXPORT-REPORT.txt", report.encode("utf-8"))
        for name, content in assets.items():
            archive.writestr(name, content)
    return output.getvalue()
