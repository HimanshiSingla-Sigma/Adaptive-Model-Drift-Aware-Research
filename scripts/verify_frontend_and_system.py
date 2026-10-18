import sys
from pathlib import Path

# Add src to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from fastapi.testclient import TestClient
from amda.api.app import app

def main():
    print("=" * 70)
    print("AMDA PHASE 6 VERIFICATION: FRONTEND DASHBOARD & SYSTEM INTEGRATION")
    print("=" * 70)

    # 1. Check frontend build assets
    dist_dir = Path("frontend/dist")
    if not dist_dir.exists() or not (dist_dir / "index.html").exists():
        print("❌ Error: frontend/dist/index.html not found! Build frontend first.")
        sys.exit(1)
    
    index_html = (dist_dir / "index.html").read_text()
    assets = list((dist_dir / "assets").glob("*"))
    print(f"✅ Frontend build verified in {dist_dir} (Index: {len(index_html)} bytes, {len(assets)} assets).")
    for a in assets:
        print(f"   • Asset: {a.name} ({a.stat().st_size} bytes)")

    # 2. Test Client Integration
    client = TestClient(app)

    # Check Root API JSON
    res_api = client.get("/", headers={"Accept": "application/json"})
    assert res_api.status_code == 200
    assert "AMDA" in res_api.json()["name"]
    assert res_api.json()["dashboard"] == "/dashboard"
    print("✅ Root API endpoint returns valid JSON metadata when Accept is application/json.")

    # Check Browser Root HTML
    res_html = client.get("/", headers={"Accept": "text/html,application/xhtml+xml"})
    assert res_html.status_code == 200
    assert "<!doctype html>" in res_html.text.lower()
    print("✅ Root endpoint serves interactive dashboard HTML when requested by a browser.")

    # Check /dashboard mount
    res_dash = client.get("/dashboard/")
    assert res_dash.status_code == 200
    assert "<div id=\"root\"></div>" in res_dash.text
    print("✅ Static dashboard mounted at /dashboard/ serves index.html with 200 OK.")

    # Check Research Protocol Endpoint
    res_proto = client.get("/api/v1/research/protocol")
    assert res_proto.status_code == 200
    proto = res_proto.json()
    assert proto["frozen"] is True
    assert proto["seeds"] == [42, 123, 456, 789, 1024]
    assert proto["weights"]["alpha_ks"] == 0.4
    assert proto["thresholds"]["theta_1"] == 0.05
    print(f"✅ Research Protocol verified: Version {proto['version']}, 5 seeds {proto['seeds']}, α={proto['weights']['alpha_ks']}.")

    # Check Benchmark Matrix
    res_matrix = client.get("/api/v1/research/benchmark-matrix")
    assert res_matrix.status_code == 200
    matrix = res_matrix.json()
    assert len(matrix) >= 5
    variants = [m["policy_variant"] for m in matrix]
    assert "A0_AMDA_FULL" in variants
    assert "B0_NO_ADAPTATION" in variants
    print(f"✅ Benchmark Matrix verified: {len(matrix)} comparative policy evaluations loaded.")

    # Check Table Exports (Markdown, LaTeX, CSV, JSON)
    for fmt in ["markdown", "latex", "csv", "json"]:
        res_export = client.get(f"/api/v1/research/export?format={fmt}")
        assert res_export.status_code == 200
        content = res_export.text
        if fmt == "markdown":
            assert "| dataset | policy_variant |" in content
        elif fmt == "latex":
            assert "\\begin{tabular}" in content
        elif fmt == "csv":
            assert "dataset,policy_variant," in content
        elif fmt == "json":
            assert len(res_export.json()) >= 5
        print(f"✅ Paper-ready export for format [{fmt.upper()}] generated successfully ({len(content)} bytes).")

    print("\n" + "=" * 70)
    print("🎉 ALL PHASE 6 FRONTEND AND SYSTEM INTEGRATION CHECKS PASSED!")
    print("=" * 70)

if __name__ == "__main__":
    main()
