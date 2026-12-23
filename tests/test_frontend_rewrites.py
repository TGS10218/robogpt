from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "web" / "frontend"
CONFIG = FRONTEND / "next.config.js"
SOURCE_SUFFIXES = {".ts", ".tsx", ".js", ".jsx"}


def test_next_rewrites_api_and_stream_to_host_docker_internal() -> None:
    text = CONFIG.read_text(encoding="utf-8")
    assert "source: '/api/:path*'" in text
    assert "destination: 'http://host.docker.internal:8000/api/:path*'" in text
    assert "source: '/stream/:path*'" in text
    assert "destination: 'http://host.docker.internal:8081/stream/:path*'" in text
    assert "http://localhost:8000" not in text
    assert "http://127.0.0.1:8000" not in text


def test_frontend_uses_claude_paths_without_query_tickets_or_next_public() -> None:
    hook = (FRONTEND / "hooks" / "useTelemetry.ts").read_text(encoding="utf-8")
    telemetry = (FRONTEND / "lib" / "telemetry.ts").read_text(encoding="utf-8")
    panel = (FRONTEND / "components" / "RobotCommandPanel.tsx").read_text(encoding="utf-8")
    queue = (FRONTEND / "components" / "ReviewQueue.tsx").read_text(encoding="utf-8")
    assert 'TELEMETRY_PATH = "/api/ws/telemetry"' in telemetry
    assert "?token" not in hook
    assert "NEXT_PUBLIC_" not in hook
    assert "/api/control-policy" not in panel
    assert "/api/review-queue" in queue
    assert "/api/rules" in queue
    assert "pages/api" not in hook
    assert not (FRONTEND / "pages" / "api").exists()
    assert not (FRONTEND / "app" / "api").exists()
    assert not (FRONTEND / "src" / "app" / "api").exists()
    leaked: list[str] = []
    for path in FRONTEND.rglob("*"):
        if "node_modules" in path.parts or ".next" in path.parts:
            continue
        if path.suffix not in SOURCE_SUFFIXES:
            continue
        text = path.read_text(encoding="utf-8")
        if "NEXT_PUBLIC_" in text:
            leaked.append(str(path.relative_to(FRONTEND)))
    assert leaked == []
