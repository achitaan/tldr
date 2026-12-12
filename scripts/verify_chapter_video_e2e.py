"""Reproducible fresh-setup end-to-end verification for TLDR's chapter-to-video workflow.

Runs from an isolated temporary TLDR_DATA_DIR (never touching saved courses,
credentials, or media), ingests a synthetic two-lecture PDF course, drives the
real web UI in headless Chrome through selection -> generation failure & retry ->
citation review -> render failure & retry -> real Manim/speech/FFmpeg render ->
video playback with captions -> separate-lesson placement across lectures, and
saves the finished playable video plus structured evidence under artifacts/.

By default, only the LLM storyboard proposal (plus controlled one-shot failure
injections) is mocked inside the isolated test subprocesses so zero external
provider calls are made. Pass --real-provider ONLY when authorized and
GEMINI_API_KEY is explicitly configured.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend" / "tldr_backend"
FRONTEND_DIR = ROOT / "frontend" / "tldr-frontend"

LECTURE_1_TITLE = "Lecture 1: Synchronous Signals and Timing Margins"
LECTURE_1_PAGES = [
    (
        "Slide 1: Synchronous Design Overview",
        "Synchronous digital systems coordinate state transitions using a shared periodic clock signal across every flip-flop.",
    ),
    (
        "Slide 2: Rising Clock Edges",
        "An edge-triggered D flip-flop samples its data input only around the rising clock edge, ignoring glitches between edges.",
    ),
    (
        "Slide 3: Setup Time Window",
        "Before the rising clock edge, the input signal must stay stable for at least the setup time t_setup. Arrival plus setup must satisfy t_arrival + t_setup <= T_clk.",
    ),
    (
        "Slide 4: Hold Time Window",
        "After the rising clock edge, the input signal must stay steady for at least the hold time t_hold so the next value does not corrupt the sampled bit.",
    ),
    (
        "Slide 5: Timing Closure Checklist",
        "Timing closure checks the slowest combinational path for setup margin and the fastest path for hold margin before tape-out.",
    ),
]

LECTURE_2_TITLE = "Lecture 2: Bus Arbitration"
LECTURE_2_PAGES = [
    (
        "Slide 1: Fixed Priority Bus Arbitration",
        "Fixed priority arbitration always grants the shared bus to the lowest-numbered requesting device.",
    ),
    (
        "Slide 2: Starvation Risk",
        "Under continuous high-priority traffic, lower-priority devices can suffer unbounded waiting called starvation.",
    ),
]


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_synthetic_pdf(pages: list[tuple[str, str]]) -> bytes:
    """Build a valid multi-page PDF 1.4 document with embedded text using Helvetica."""
    objects: list[bytes] = []
    # 1: Catalog, 2: Pages, 3: Font
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    page_obj_nums = [4 + i * 2 for i in range(len(pages))]
    kids = " ".join(f"{num} 0 R" for num in page_obj_nums)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode("ascii"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    for index, (heading, body) in enumerate(pages):
        content_num = 5 + index * 2
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 396] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_num} 0 R >>".encode("ascii")
        )
        # Wrap body lines cleanly to ~68 chars so rendered slide images look neat too.
        words = body.split()
        lines: list[str] = []
        current = ""
        for word in words:
            if len(current) + len(word) + 1 > 68:
                lines.append(current)
                current = word
            else:
                current = f"{current} {word}".strip()
        if current:
            lines.append(current)

        commands = [
            "BT",
            "/F1 20 Tf",
            "48 330 Td",
            f"({_pdf_escape(heading)}) Tj",
            "/F1 13 Tf",
            "0 -36 Td",
        ]
        for line_idx, line in enumerate(lines):
            if line_idx > 0:
                commands.append("0 -22 Td")
            commands.append(f"({_pdf_escape(line)}) Tj")
        commands.append("ET")
        stream = "\n".join(commands).encode("latin-1")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream")

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj_id, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{obj_id} 0 obj\n".encode("ascii"))
        out.extend(obj)
        out.extend(b"\nendobj\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def _load_state(state_path: Path) -> dict:
    if not state_path.is_file():
        return {}
    return json.loads(state_path.read_text(encoding="utf-8"))


def _save_state(state_path: Path, data: dict) -> None:
    tmp = state_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(state_path)


def _install_mock_harness(provider_mode: str, state_path: Path, trace_path: Path) -> None:
    """Install isolated test-harness patches strictly inside this script's subprocesses."""
    import study.jobs as study_jobs
    import study.provider as study_provider
    import study.rendering as study_rendering
    import study.views as study_views

    if provider_mode == "mocked":
        def fake_configuration():
            return {
                "provider": "gemini",
                "model": "gemini-2.5-flash (mocked local E2E)",
                "generation_enabled": True,
                "configuration_issues": [],
                "quota_paused": False,
            }

        study_provider.configuration = fake_configuration
        study_views.configuration = fake_configuration

        def fake_generate_json(prompt: str, *, cancelled=None, images=None):
            marker = "EVIDENCE:\n"
            if marker not in prompt:
                raise ValueError("Mock harness expected EVIDENCE JSON block in prompt.")
            evidence_line = prompt.split(marker, 1)[1].split("\n", 1)[0]
            evidence = json.loads(evidence_line)
            page_ids = [item["page_id"] for item in evidence]
            source_ids = sorted({item["source_id"] for item in evidence})
            page_numbers = [item["page_number"] for item in evidence]

            state = _load_state(state_path)
            gen_calls = int(state.get("generation_calls", 0)) + 1
            state["generation_calls"] = gen_calls

            with trace_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "call": gen_calls,
                    "source_ids": source_ids,
                    "page_ids": page_ids,
                    "page_numbers": page_numbers,
                    "image_count": len(images or []),
                }) + "\n")

            # Controlled fault #1: on the very first scoped draft attempt for Pages 3-4,
            # return an out-of-scope citation (Page 1) so the REAL backend rejects it.
            if state.get("inject_out_of_scope_once") and not state.get("out_of_scope_injected") and page_numbers == [3, 4]:
                state["out_of_scope_injected"] = True
                _save_state(state_path, state)
                bad_page_id = int(state["lecture1_page1_id"])
                bad_quote = str(state["lecture1_page1_text"])[:120]
                return {
                    "spec": {
                        "id": "invalid-scope-attempt",
                        "title": "Out of Scope Attempt",
                        "target_minutes": 10,
                        "learning_objectives": ["Should be rejected by backend scope enforcement."],
                        "chapters": [{
                            "id": "ch-invalid",
                            "title": "Out of Scope",
                            "objective": "Trigger scope validation failure.",
                            "scenes": [{
                                "id": "scene-invalid",
                                "title": "Forbidden Page Reference",
                                "objective": "Reference page 1 outside selection.",
                                "narration": "This draft attempts to cite page one even though only pages three and four were selected.",
                                "source_refs": [f"p{bad_page_id}"],
                                "objects": [{"id": "txt-bad", "kind": "text", "label": "Forbidden", "text": "Forbidden page 1"}],
                                "steps": [{"object_ids": ["txt-bad"], "caption": "Invalid citation"}],
                            }],
                        }],
                    },
                    "citations": [{"page_id": bad_page_id, "quote": bad_quote}],
                }

            _save_state(state_path, state)

            # Build a clean storyboard citing ONLY the selected pages provided in evidence.
            first = evidence[0]
            second = evidence[1] if len(evidence) > 1 else evidence[0]
            first_ref = f"p{first['page_id']}"
            second_ref = f"p{second['page_id']}"
            first_quote = first["text"].strip()[:160]
            second_quote = second["text"].strip()[:160]

            if page_numbers == [3, 4]:
                spec = {
                    "id": "setup-hold-windows",
                    "title": "Setup and Hold Windows",
                    "target_minutes": 10,
                    "learning_objectives": [
                        "Verify setup margin before the rising clock edge.",
                        "Verify hold margin after the rising clock edge.",
                    ],
                    "chapters": [{
                        "id": "ch-timing-windows",
                        "title": "Setup and Hold Timing",
                        "objective": "Bound data stability before and after the rising clock edge.",
                        "scenes": [
                            {
                                "id": "scene-setup-window",
                                "title": "Setup Time Before the Edge",
                                "objective": "Explain why data must settle before the clock rises.",
                                "narration": (
                                    "Before the rising clock edge, the input signal must stay stable for at least the setup time. "
                                    "Check that signal arrival time plus setup time stays within the clock period."
                                ),
                                "source_refs": [first_ref],
                                "objects": [
                                    {
                                        "id": "sig-setup",
                                        "kind": "timing",
                                        "label": "Clock and Data Signals",
                                        "signals": [
                                            {"name": "CLK", "values": [0, 0, 1, 1, 0, 0]},
                                            {"name": "D", "values": [0, 1, 1, 1, 1, 0]},
                                        ],
                                    },
                                    {
                                        "id": "eq-setup",
                                        "kind": "equation",
                                        "label": "Setup Margin Inequality",
                                        "text": "t_arrival + t_setup <= T_clk",
                                        "latex": r"t_{\text{arrival}} + t_{\text{setup}} \le T_{\text{clk}}",
                                    },
                                ],
                                "steps": [
                                    {"object_ids": ["sig-setup"], "caption": "Data settles before the rising clock edge."},
                                    {
                                        "object_ids": ["sig-setup", "eq-setup"],
                                        "caption": "Arrival plus setup time must fit inside the clock period.",
                                        "narration_anchor": "Check that signal arrival time",
                                    },
                                ],
                            },
                            {
                                "id": "scene-hold-window",
                                "title": "Hold Time After the Edge",
                                "objective": "Explain why data must remain steady after the clock rises.",
                                "narration": (
                                    "After the rising clock edge, the input must stay steady for at least the hold time. "
                                    "This prevents the next incoming value from corrupting the sampled bit."
                                ),
                                "source_refs": [second_ref],
                                "objects": [
                                    {
                                        "id": "txt-hold",
                                        "kind": "text",
                                        "label": "Hold Window Rule",
                                        "text": "Keep D steady for t_hold after the rising clock edge.",
                                    },
                                ],
                                "steps": [
                                    {"object_ids": ["txt-hold"], "caption": "Hold margin protects the captured sample."},
                                ],
                            },
                        ],
                    }],
                }
            else:
                spec = {
                    "id": f"scoped-pages-{'-'.join(map(str, page_numbers))}",
                    "title": f"Clock Edge Foundations (Pages {page_numbers[0]}-{page_numbers[-1]})",
                    "target_minutes": 10,
                    "learning_objectives": ["Summarize the selected slides with exact page citations."],
                    "chapters": [{
                        "id": "ch-foundations",
                        "title": "Synchronous Clock Foundations",
                        "objective": "Introduce shared clocks and edge-triggered sampling.",
                        "scenes": [{
                            "id": "scene-foundations",
                            "title": "Shared Clock and Rising Edge Sampling",
                            "objective": "Connect synchronous state updates to rising clock edges.",
                            "narration": (
                                "Synchronous systems coordinate state updates with a shared periodic clock signal. "
                                "An edge-triggered flip-flop captures its input around the rising edge."
                            ),
                            "source_refs": [first_ref] if first_ref == second_ref else [first_ref, second_ref],
                            "objects": [{
                                "id": "txt-foundations",
                                "kind": "text",
                                "label": "Synchronous Clock Rule",
                                "text": "Shared clock coordinates edge-triggered flip-flop sampling.",
                            }],
                            "steps": [{"object_ids": ["txt-foundations"], "caption": "Shared clock drives edge sampling."}],
                        }],
                    }],
                }

            citations = [{"page_id": first["page_id"], "quote": first_quote}]
            if second["page_id"] != first["page_id"]:
                citations.append({"page_id": second["page_id"], "quote": second_quote})
            return {"spec": spec, "citations": citations}

        study_jobs.generate_json = fake_generate_json

    # Controlled fault #2: inject a single sanitized RenderError on the first render attempt
    # so the E2E test verifies Step 4 error state + inline Retry render -> real Manim render!
    real_render_lesson = study_rendering.render_lesson

    def wrapped_render_lesson(lesson, output_dir, cache_dir, **kwargs):
        state = _load_state(state_path)
        if state.get("inject_render_error_once") and not state.get("render_error_injected"):
            state["render_error_injected"] = True
            _save_state(state_path, state)
            raise study_rendering.RenderError(
                "Simulated transient local renderer interruption for recovery verification. Click Retry render to run local rendering."
            )
        return real_render_lesson(lesson, output_dir, cache_dir, **kwargs)

    study_rendering.render_lesson = wrapped_render_lesson


def _internal_serve_api(port: int, provider_mode: str, state_path: Path, trace_path: Path) -> None:
    sys.path.insert(0, str(BACKEND_DIR))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tldr_backend.settings")
    import django
    from django.core.management import call_command

    django.setup()
    _install_mock_harness(provider_mode, state_path, trace_path)
    call_command("runserver", f"127.0.0.1:{port}", use_reloader=False, verbosity=1)


def _internal_run_worker(provider_mode: str, state_path: Path, trace_path: Path) -> None:
    sys.path.insert(0, str(BACKEND_DIR))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tldr_backend.settings")
    import django
    from django.core.management import call_command

    django.setup()
    _install_mock_harness(provider_mode, state_path, trace_path)
    call_command("study_worker")


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((host, port)) == 0


def _wait_http(url: str, timeout: float = 30.0) -> dict | str:
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                if resp.headers.get("Content-Type", "").startswith("application/json"):
                    return json.loads(body)
                return body
        except Exception as exc:
            last_error = str(exc)
            time.sleep(0.3)
    raise RuntimeError(f"Timed out waiting for {url}: {last_error}")


def _api_json(base_url: str, path: str, *, method: str = "GET", payload: dict | None = None) -> dict | list:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _upload_pdf(base_url: str, course_id: int, title: str, filename: str, content: bytes) -> dict:
    boundary = "----TldrSyntheticPdfBoundary987654"
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"course\"\r\n\r\n{course_id}\r\n".encode("utf-8"),
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"title\"\r\n\r\n{title}\r\n".encode("utf-8"),
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            f"Content-Type: application/pdf\r\n\r\n"
        ).encode("utf-8")
        + content
        + b"\r\n",
        f"--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{base_url}/api/sources/",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _kill_process_group(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                proc.wait(timeout=5)
    except ProcessLookupError:
        pass


def _inspect_video_media(video_path: Path, captions_path: Path) -> dict:
    import av

    with av.open(str(video_path)) as container:
        video_streams = list(container.streams.video)
        audio_streams = list(container.streams.audio)
        subtitle_streams = list(container.streams.subtitles)
        assert video_streams, "MP4 is missing a video stream"
        assert audio_streams, "MP4 is missing an audio stream"
        assert subtitle_streams, "MP4 is missing an embedded subtitle stream"
        v = video_streams[0]
        duration_seconds = float(container.duration or 0) / av.time_base
        media_info = {
            "size_bytes": video_path.stat().st_size,
            "duration_seconds": round(duration_seconds, 3),
            "width": v.width,
            "height": v.height,
            "fps": round(float(v.average_rate or 0), 3),
            "video_codec": v.codec_context.name,
            "audio_codec": audio_streams[0].codec_context.name,
            "audio_sample_rate": audio_streams[0].sample_rate,
            "subtitle_codec": subtitle_streams[0].codec_context.name,
        }
    assert media_info["width"] == 1280 and media_info["height"] == 720, media_info
    assert abs(media_info["fps"] - 30.0) <= 0.1, media_info
    assert media_info["duration_seconds"] > 5.0, media_info

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        import imageio_ffmpeg
        ffmpeg_bin = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(
        [ffmpeg_bin, "-v", "error", "-xerror", "-i", str(video_path), "-f", "null", "-"],
        check=True,
        capture_output=True,
        text=True,
    )
    vtt_text = captions_path.read_text(encoding="utf-8")
    cue_timestamps = re.findall(r"\d{2}:\d{2}:\d{2}\.\d{3} --> \d{2}:\d{2}:\d{2}\.\d{3}", vtt_text)
    assert vtt_text.startswith("WEBVTT"), "captions.vtt does not start with WEBVTT"
    assert len(cue_timestamps) >= 2, f"Expected >=2 WebVTT cues, got {len(cue_timestamps)}"
    media_info["ffmpeg_null_decode_errors"] = 0
    media_info["webvtt_cue_count"] = len(cue_timestamps)
    return media_info


def run_e2e(args: argparse.Namespace) -> int:
    provider_mode = "real" if args.real_provider else "mocked"
    if provider_mode == "real" and not os.environ.get("GEMINI_API_KEY", "").strip():
        print("Refusing --real-provider because GEMINI_API_KEY is not configured in the environment.", file=sys.stderr)
        return 2

    if _port_open("127.0.0.1", args.backend_port):
        print(f"Backend port 127.0.0.1:{args.backend_port} is already in use.", file=sys.stderr)
        return 2
    if _port_open("127.0.0.1", args.frontend_port):
        print(f"Frontend port 127.0.0.1:{args.frontend_port} is already in use.", file=sys.stderr)
        return 2

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    screenshots_dir = output_dir / "screenshots"
    screenshots_dir.mkdir(parents=True, exist_ok=True)

    backend_proc: subprocess.Popen | None = None
    worker_proc: subprocess.Popen | None = None
    frontend_proc: subprocess.Popen | None = None

    with tempfile.TemporaryDirectory(prefix="tldr-chapter-e2e-") as tmp_dir:
        data_dir = Path(tmp_dir) / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        state_path = Path(tmp_dir) / "e2e_harness_state.json"
        trace_path = Path(tmp_dir) / "provider_trace.jsonl"
        _save_state(state_path, {
            "inject_out_of_scope_once": provider_mode == "mocked",
            "inject_render_error_once": True,
        })

        env = os.environ.copy()
        env["TLDR_DATA_DIR"] = str(data_dir)
        env["PYTHONUNBUFFERED"] = "1"
        if provider_mode == "mocked":
            env.pop("GEMINI_API_KEY", None)

        # 1. Fresh database migration.
        subprocess.run(
            [sys.executable, str(BACKEND_DIR / "manage.py"), "migrate", "--noinput"],
            cwd=str(ROOT),
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )

        # 2. Start isolated Django API, persistent study_worker, and Vite dev server.
        api_log = (output_dir / "backend-api.log").open("w", encoding="utf-8")
        worker_log = (output_dir / "backend-worker.log").open("w", encoding="utf-8")
        frontend_log = (output_dir / "frontend-vite.log").open("w", encoding="utf-8")
        try:
            popen_kwargs = {"start_new_session": True} if os.name != "nt" else {}
            backend_proc = subprocess.Popen(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--internal-serve-api",
                    "--backend-port",
                    str(args.backend_port),
                    "--provider-mode",
                    provider_mode,
                    "--state-file",
                    str(state_path),
                    "--trace-file",
                    str(trace_path),
                ],
                cwd=str(ROOT),
                env=env,
                stdout=api_log,
                stderr=subprocess.STDOUT,
                **popen_kwargs,
            )
            worker_proc = subprocess.Popen(
                [
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--internal-run-worker",
                    "--provider-mode",
                    provider_mode,
                    "--state-file",
                    str(state_path),
                    "--trace-file",
                    str(trace_path),
                ],
                cwd=str(ROOT),
                env=env,
                stdout=worker_log,
                stderr=subprocess.STDOUT,
                **popen_kwargs,
            )

            api_base = f"http://127.0.0.1:{args.backend_port}"
            status_payload = _wait_http(f"{api_base}/api/status/", timeout=30.0)
            assert isinstance(status_payload, dict), status_payload
            assert status_payload.get("rendering", {}).get("ready") is True, f"Renderer not ready: {status_payload.get('rendering')}"

            # Wait for worker heartbeat to confirm study_worker is live.
            heartbeat_deadline = time.monotonic() + 20.0
            while time.monotonic() < heartbeat_deadline:
                status_payload = _api_json(api_base, "/api/status/")
                if isinstance(status_payload, dict) and status_payload.get("worker", {}).get("running"):
                    break
                time.sleep(0.3)
            assert status_payload.get("worker", {}).get("running"), f"Worker did not start: {status_payload}"

            fe_env = env.copy()
            fe_env["TLDR_BACKEND_PORT"] = str(args.backend_port)
            npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
            frontend_proc = subprocess.Popen(
                [npm_cmd, "run", "dev", "--", "--host", "127.0.0.1", "--port", str(args.frontend_port), "--strictPort"],
                cwd=str(FRONTEND_DIR),
                env=fe_env,
                stdout=frontend_log,
                stderr=subprocess.STDOUT,
                **popen_kwargs,
            )
            frontend_base = f"http://127.0.0.1:{args.frontend_port}"
            _wait_http(frontend_base, timeout=30.0)

            # 3. Seed synthetic two-lecture course via REAL multipart PDF upload + REAL ingestion worker.
            course = _api_json(
                api_base,
                "/api/courses/",
                method="POST",
                payload={"name": "ECE 224 Synthetic Timing", "description": "Fresh-setup synthetic lecture verification course."},
            )
            course_id = int(course["id"])
            pdf1 = build_synthetic_pdf(LECTURE_1_PAGES)
            pdf2 = build_synthetic_pdf(LECTURE_2_PAGES)
            src1 = _upload_pdf(api_base, course_id, LECTURE_1_TITLE, "lecture1-synchronous-timing.pdf", pdf1)
            src2 = _upload_pdf(api_base, course_id, LECTURE_2_TITLE, "lecture2-bus-arbitration.pdf", pdf2)

            ingest_deadline = time.monotonic() + 45.0
            sources_ready = []
            while time.monotonic() < ingest_deadline:
                sources_ready = _api_json(api_base, f"/api/sources/?course={course_id}")
                if len(sources_ready) == 2 and all(s["status"] == "ready" for s in sources_ready):
                    break
                time.sleep(0.4)
            assert len(sources_ready) == 2 and all(s["status"] == "ready" for s in sources_ready), sources_ready
            lecture1 = next(s for s in sources_ready if s["id"] == src1["id"])
            lecture2 = next(s for s in sources_ready if s["id"] == src2["id"])
            assert len(lecture1["pages"]) == 5, f"Expected 5 pages for Lecture 1, got {len(lecture1['pages'])}"
            assert len(lecture2["pages"]) == 2, f"Expected 2 pages for Lecture 2, got {len(lecture2['pages'])}"

            # Record Lecture 1 Page 1 ID/text for controlled out-of-scope citation injection.
            state = _load_state(state_path)
            state["lecture1_page1_id"] = lecture1["pages"][0]["id"]
            state["lecture1_page1_text"] = lecture1["pages"][0]["text"]
            _save_state(state_path, state)

            # 4. Run real browser E2E verification via Playwright against the running app.
            browser_report_path = output_dir / "browser-report.json"
            browser_env = env.copy()
            browser_env.update({
                "TLDR_E2E_URL": frontend_base,
                "TLDR_E2E_COURSE_ID": str(course_id),
                "TLDR_E2E_LECTURE1_TITLE": LECTURE_1_TITLE,
                "TLDR_E2E_LECTURE2_TITLE": LECTURE_2_TITLE,
                "TLDR_E2E_OUTPUT_DIR": str(output_dir),
                "TLDR_E2E_REPORT_PATH": str(browser_report_path),
                "TLDR_E2E_PROVIDER_MODE": provider_mode,
            })
            node_cmd = "node.exe" if os.name == "nt" else "node"
            subprocess.run(
                [node_cmd, str(FRONTEND_DIR / "scripts" / "verify-chapter-video-e2e.mjs")],
                cwd=str(FRONTEND_DIR),
                env=browser_env,
                check=True,
            )
            browser_report = json.loads(browser_report_path.read_text(encoding="utf-8"))

            # 5. Independent API + media + provider-prompt audit.
            lessons_after = _api_json(api_base, f"/api/lessons/?course={course_id}")
            lesson1 = next(item for item in lessons_after if item["title"] == "Setup and Hold Windows")
            lesson2 = next(item for item in lessons_after if item["title"] == "Clock Edge Foundations")
            assert lesson1["id"] != lesson2["id"], "Lessons must remain separate records"

            l1_page3 = lecture1["pages"][2]["id"]
            l1_page4 = lecture1["pages"][3]["id"]
            l1_page1 = lecture1["pages"][0]["id"]
            l1_page2 = lecture1["pages"][1]["id"]
            assert lesson1["study_scope"] == {
                "source_id": lecture1["id"],
                "page_ids": [l1_page3, l1_page4],
                "label": "Setup and Hold Windows",
                "kind": "chapter",
            }, lesson1["study_scope"]
            assert lesson2["study_scope"] == {
                "source_id": lecture1["id"],
                "page_ids": [l1_page1, l1_page2],
                "label": "Clock Edge Foundations",
                "kind": "chapter",
            }, lesson2["study_scope"]

            rev1 = lesson1["revisions"][-1]
            rev1_cites = rev1["citations"]
            assert len(rev1_cites) >= 1
            assert all(c["source_id"] == lecture1["id"] and c["page_id"] in {l1_page3, l1_page4} for c in rev1_cites), rev1_cites

            rev2 = lesson2["revisions"][-1]
            rev2_cites = rev2["citations"]
            assert len(rev2_cites) >= 1
            assert all(c["source_id"] == lecture1["id"] and c["page_id"] in {l1_page1, l1_page2} for c in rev2_cites), rev2_cites

            # Verify provider trace never saw out-of-scope pages.
            provider_trace = []
            if trace_path.is_file():
                provider_trace = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines() if line.strip()]
                assert len(provider_trace) >= 3, provider_trace
                # Calls 1 and 2 are for Lesson 1 (Pages 3-4)
                for call in provider_trace[:2]:
                    assert call["source_ids"] == [lecture1["id"]], call
                    assert call["page_ids"] == [l1_page3, l1_page4], call
                    assert call["page_numbers"] == [3, 4], call
                # Call 3 is for Lesson 2 (Pages 1-2)
                assert provider_trace[2]["source_ids"] == [lecture1["id"]], provider_trace[2]
                assert provider_trace[2]["page_ids"] == [l1_page1, l1_page2], provider_trace[2]
                assert provider_trace[2]["page_numbers"] == [1, 2], provider_trace[2]

            # Copy rendered media artifacts out of temp TLDR_DATA_DIR into output_dir.
            render_dir = data_dir / "media" / "renders" / str(rev1["id"])
            for filename in ("lesson.mp4", "captions.vtt", "transcript.txt", "poster.jpg", "manifest.json"):
                src_file = render_dir / filename
                assert src_file.is_file(), f"Missing rendered artifact: {src_file}"
                shutil.copy2(src_file, output_dir / filename)

            media_audit = _inspect_video_media(output_dir / "lesson.mp4", output_dir / "captions.vtt")
            manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))

            final_report = {
                "status": "passed",
                "provider_mode": provider_mode,
                "real_provider_calls": provider_mode == "real",
                "rendering_status": status_payload.get("rendering"),
                "mocked_components": (
                    [
                        "LLM storyboard JSON proposal (study.jobs.generate_json patched inside isolated E2E worker only)",
                        "Provider availability configuration (study.provider.configuration patched inside isolated E2E processes only)",
                        "Controlled one-shot out-of-scope citation proposal on attempt 1 (to verify real backend scope rejection + UI recovery)",
                        "Controlled one-shot RenderError on render attempt 1 (to verify real job failure surfacing + UI Retry render recovery)",
                    ]
                    if provider_mode == "mocked"
                    else [
                        "Controlled one-shot RenderError on render attempt 1 (to verify real job failure surfacing + UI Retry render recovery)",
                    ]
                ),
                "real_components_verified": [
                    "Fresh isolated TLDR_DATA_DIR + Django migrate --noinput",
                    "Real multipart PDF upload & pypdfium2 multi-page ingestion via study_worker (Lecture 1: 5 pages, Lecture 2: 2 pages)",
                    "Real frozen study_scope validation & strict out-of-scope citation rejection in study/lesson_scope.py and study/jobs.py",
                    "Real LessonWorkflowBar selection display, 5-step progress, and inline Retry generation & Retry render recovery in Chrome",
                    "Real draft citation scope audit & Inspect page navigation in Chrome",
                    f"Real local Manim + MathJax SVG + {manifest.get('narration_engine')} + FFmpeg video & WebVTT rendering",
                    "Real HTTP /media/ range-served MP4 playback and WebVTT caption verification in Chrome + independent PyAV & FFmpeg null decode",
                    "Real separate-lesson coexistence on Lecture 1 and strict exclusion under Lecture 2",
                    "Real responsive layout overflow check at 1600x1000, 1024x768, and 390x844 with zero pageerrors",
                ],
                "synthetic_course": {
                    "course_id": course_id,
                    "lecture1": {"id": lecture1["id"], "title": lecture1["title"], "page_count": len(lecture1["pages"]), "page_ids": [p["id"] for p in lecture1["pages"]]},
                    "lecture2": {"id": lecture2["id"], "title": lecture2["title"], "page_count": len(lecture2["pages"]), "page_ids": [p["id"] for p in lecture2["pages"]]},
                },
                "scope_and_lessons_audit": {
                    "lesson1_id": lesson1["id"],
                    "lesson1_revision_id": rev1["id"],
                    "lesson1_scope": lesson1["study_scope"],
                    "lesson1_cited_page_ids": [c["page_id"] for c in rev1_cites],
                    "lesson1_cited_page_numbers": [c["page_number"] for c in rev1_cites],
                    "lesson2_id": lesson2["id"],
                    "lesson2_revision_id": rev2["id"],
                    "lesson2_scope": lesson2["study_scope"],
                    "lesson2_cited_page_ids": [c["page_id"] for c in rev2_cites],
                    "lesson2_cited_page_numbers": [c["page_number"] for c in rev2_cites],
                    "separate_lesson_ids_verified": lesson1["id"] != lesson2["id"],
                    "provider_evidence_trace": provider_trace,
                },
                "media_audit": {
                    **media_audit,
                    "caption_alignment": manifest.get("caption_alignment"),
                    "narration_engine": manifest.get("narration_engine"),
                    "voice": manifest.get("voice"),
                },
                "browser_verification": browser_report,
                "artifacts": {
                    "video": str(output_dir / "lesson.mp4"),
                    "captions": str(output_dir / "captions.vtt"),
                    "transcript": str(output_dir / "transcript.txt"),
                    "poster": str(output_dir / "poster.jpg"),
                    "manifest": str(output_dir / "manifest.json"),
                    "screenshots": browser_report.get("screenshots", {}),
                },
            }
            (output_dir / "report.json").write_text(json.dumps(final_report, indent=2), encoding="utf-8")
            print(json.dumps(final_report, indent=2))
            return 0
        finally:
            _kill_process_group(frontend_proc)
            _kill_process_group(worker_proc)
            _kill_process_group(backend_proc)
            api_log.close()
            worker_log.close()
            frontend_log.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify TLDR chapter-to-playable-video end-to-end from a fresh setup.")
    parser.add_argument("--output-dir", default=str(ROOT / "artifacts" / "chapter-video-e2e"))
    parser.add_argument("--real-provider", action="store_true", help="Use real configured Gemini provider (requires GEMINI_API_KEY).")
    parser.add_argument("--backend-port", type=int, default=8766)
    parser.add_argument("--frontend-port", type=int, default=5174)
    # Internal subprocess dispatch flags (not for manual use)
    parser.add_argument("--internal-serve-api", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--internal-run-worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--provider-mode", default="mocked", help=argparse.SUPPRESS)
    parser.add_argument("--state-file", default="", help=argparse.SUPPRESS)
    parser.add_argument("--trace-file", default="", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.internal_serve_api:
        _internal_serve_api(args.backend_port, args.provider_mode, Path(args.state_file), Path(args.trace_file))
        return 0
    if args.internal_run_worker:
        _internal_run_worker(args.provider_mode, Path(args.state_file), Path(args.trace_file))
        return 0
    return run_e2e(args)


if __name__ == "__main__":
    raise SystemExit(main())
