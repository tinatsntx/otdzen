from pathlib import Path
import hashlib
import shutil
import struct
import subprocess
import zlib

import pytest

from services.evaluation import public_launch_conversion
from services.evaluation.public_launch_conversion import evaluate_public_launch_conversion


REPO_ROOT = Path(__file__).resolve().parent


APPROVED_DESCRIPTION = (
    "Upload your dealer quotes, catch added fees, and compare them on the clean out-the-door number. "
    "Then get counter suggestions you send yourself."
)
NEW_TITLE = "OTDZEN - Compare Dealer Quotes by Clean Out-the-Door Price"
COPY_SURFACES = [
    ("hero copy", "apps/web/src/content/marketingCopy.ts", "Counter with confidence."),
    ("rendered hero", "apps/web/src/app/page.tsx", "{homePageCopy.hero.headline}"),
    ("light logo", "apps/web/public/otdzen-logo-horizontal-light.svg", "SEE THE REAL PRICE."),
    ("reverse logo", "apps/web/public/otdzen-logo-horizontal-reverse.svg", "SEE THE REAL PRICE."),
    ("home description", "apps/web/src/app/page.tsx", APPROVED_DESCRIPTION),
    ("layout description", "apps/web/src/app/layout.tsx", APPROVED_DESCRIPTION),
    ("layout image alt", "apps/web/src/app/layout.tsx", 'alt: "' + APPROVED_DESCRIPTION + '"'),
    ("SEO description", "apps/web/src/lib/seo.ts", APPROVED_DESCRIPTION),
    ("SEO image alt", "apps/web/src/lib/seo.ts", "alt: description"),
    ("structured description", "apps/web/src/lib/structured-data.ts", APPROVED_DESCRIPTION),
    ("manifest description", "apps/web/public/site.webmanifest", APPROVED_DESCRIPTION),
    ("footer", "apps/web/src/components/MarketingFooter.tsx", APPROVED_DESCRIPTION),
    ("home title", "apps/web/src/app/page.tsx", NEW_TITLE),
    ("layout title", "apps/web/src/app/layout.tsx", NEW_TITLE),
    ("SEO default title", "apps/web/src/lib/seo.ts", NEW_TITLE),
]
GUARD_FILES = {
    "apps/web/src/components/marketing/SampleTeardownPreview.tsx",
    "apps/web/src/app/sample-teardown/page.tsx",
    "apps/web/src/components/PublicQuoteAuditWorkbench.tsx",
    "apps/web/src/app/audit/page.tsx",
    "apps/web/public/og-image.png",
}


@pytest.fixture
def public_copy_repo(tmp_path):
    for relative in {item[1] for item in COPY_SURFACES} | GUARD_FILES:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / relative, target)
    return tmp_path


@pytest.mark.parametrize("word", ["HaGgLiNg", "nEgOtIaTiNg", "Autopilot", "AUTO-PILOT"])
@pytest.mark.parametrize("surface,relative,anchor", COPY_SURFACES, ids=[item[0] for item in COPY_SURFACES])
def test_public_copy_guard_rejects_claim_stems_on_each_surface(public_copy_repo, surface, relative, anchor, word):
    path = public_copy_repo / relative
    text = path.read_text()
    assert anchor in text
    if surface == "rendered hero":
        replacement = anchor + f"<span>{word}</span>"
    elif surface == "layout image alt":
        replacement = 'alt: "' + APPROVED_DESCRIPTION + f' {word}"'
    elif surface == "SEO image alt":
        replacement = f'alt: "{word}"'
    else:
        replacement = anchor + " " + word
    path.write_text(text.replace(anchor, replacement, 1))
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not check.passed
    assert any("contains forbidden copy" in failure and word in failure for failure in check.failures)


@pytest.mark.parametrize("control", ["source identifiers", "SVG internals", "article descriptions", "gated disclosure"])
def test_public_copy_guard_ignores_non_claims_and_preserves_disclosures(public_copy_repo, control):
    web = public_copy_repo / "apps" / "web"
    if control == "source identifiers":
        for relative in ("src/app/page.tsx", "src/app/layout.tsx", "src/lib/seo.ts", "src/lib/structured-data.ts", "src/components/MarketingFooter.tsx"):
            path = web / relative
            path.write_text(path.read_text() + '\nimport { AutoPilotWidget } from "./negotiating";\nconst hagglingId = "Autopilot";\n// description: "Negotiation"\n')
        path = web / "src/components/MarketingFooter.tsx"
        path.write_text(path.read_text().replace('className="border-t', 'className="Autopilot negotiating haggling border-t', 1))
    elif control == "SVG internals":
        for variant in ("light", "reverse"):
            path = web / "public" / f"otdzen-logo-horizontal-{variant}.svg"
            path.write_text(path.read_text().replace("</svg>", '<defs id="Autopilot"><style>.negotiating { fill: red; }</style><text>Haggling</text></defs><g display="none"><text>Negotiation</text></g><text style="visibility: hidden">Autopilot</text></svg>'))
    elif control == "article descriptions":
        path = web / "src/lib/structured-data.ts"
        path.write_text(path.read_text().replace("OTDZEN buyer guides covering", "Negotiating and haggling: buyer guides covering", 1))
    else:
        path = web / "src/app/page.tsx"
        path.write_text(path.read_text().replace("</section>", "</section><p>Autopilot Buy is apply-only and not yet open.</p>", 1))
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert check.passed, check.failures
    assert check.details["guarded_surface_count"] == 12


def test_public_copy_guard_rejects_claims_in_every_page_title(public_copy_repo):
    web = public_copy_repo / "apps" / "web"
    for relative in ("src/app/page.tsx", "src/app/layout.tsx", "src/lib/seo.ts"):
        path = web / relative
        text = path.read_text()
        assert NEW_TITLE in text
        path.write_text(text.replace(NEW_TITLE, "AUTOPILOT HAGGLING NEGOTIATION"))
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not check.passed
    for label in ("homepage metadata title", "layout titles", "default SEO title"):
        assert any(failure.startswith(f"{label} contains forbidden copy") for failure in check.failures), label


@pytest.mark.parametrize("occurrence", [0, 1, 2], ids=["openGraph title", "root title", "twitter title"])
def test_public_copy_guard_rejects_claims_in_each_layout_title(public_copy_repo, occurrence):
    path = public_copy_repo / "apps/web/src/app/layout.tsx"
    parts = path.read_text().split(NEW_TITLE)
    assert len(parts) == 4
    path.write_text("".join(part + (("Haggle" if index == occurrence else NEW_TITLE) if index < 3 else "") for index, part in enumerate(parts)))
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not check.passed
    assert "layout titles contains forbidden copy: Haggle" in check.failures


@pytest.mark.parametrize(
    "relative,anchor,replacement",
    [
        ("apps/web/src/components/marketing/SampleTeardownPreview.tsx", 'action: "$99 Texas pilot (apply, not yet open)"', 'action: "Start Autopilot Buy"'),
        ("apps/web/src/app/sample-teardown/page.tsx", "Apply for the $99 Texas pilot", "START AUTOPILOT BUY"),
        ("apps/web/src/components/PublicQuoteAuditWorkbench.tsx", "Apply for the $99 Texas pilot", "Start\n            auto-pilot Buy when ready"),
        ("apps/web/src/app/audit/page.tsx", '"$99 Texas pilot (apply, not yet open)"', '"Start Autopilot when ready"'),
        ("apps/web/src/components/PublicQuoteAuditWorkbench.tsx", "Apply for the $99 Texas pilot", 'Start{" "}Autopilot Buy'),
        ("apps/web/src/components/PublicQuoteAuditWorkbench.tsx", "Apply for the $99 Texas pilot", "Start{' '}\n            Autopilot"),
        ("apps/web/src/components/PublicQuoteAuditWorkbench.tsx", "Apply for the $99 Texas pilot", "Start{ ` ` }auto-pilot"),
        ("apps/web/src/app/sample-teardown/page.tsx", "Apply for the $99 Texas pilot", "Start&nbsp;Autopilot"),
    ],
    ids=[
        "CTA ladder", "sample teardown page", "post-audit CTA row", "audit path steps",
        "JSX double-quote space", "JSX single-quote space and newline", "JSX template space", "nbsp entity",
    ],
)
def test_public_copy_guard_rejects_start_autopilot(public_copy_repo, relative, anchor, replacement):
    path = public_copy_repo / relative
    text = path.read_text()
    assert anchor in text
    path.write_text(text.replace(anchor, replacement, 1))
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not check.passed
    assert any("contains forbidden CTA" in failure for failure in check.failures)


def test_public_copy_guard_ignores_start_autopilot_identifiers_and_comments(public_copy_repo):
    path = public_copy_repo / "apps/web/src/components/marketing/SampleTeardownPreview.tsx"
    path.write_text(path.read_text() + '\n// Start Autopilot\nconst onTrackStartAutopilot = "audit_start_autopilot_click";\n')
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert check.passed, check.failures


APPROVED_PILOT_CLAUSE = "Dealer outreach is only part of the $99 Texas pilot (apply, not yet open)."
TERMS_ANCHOR = "and OTDZEN doesn't contact dealers."
TERMS_FAILURE = "$19 Deal Check terms contain dealer-outreach claim"


@pytest.mark.parametrize(
    "anchor,replacement,expected",
    [
        ('(apply, not yet open).",', '(apply, not yet open). OTDZEN contacts dealers for you.",', "homepage hero contains dealer-outreach claim"),
        (APPROVED_PILOT_CLAUSE, "Dealer outreach is included.", "homepage hero contains dealer-outreach claim"),
        ('(apply, not yet open).",', '(apply, not yet open). OTDZEN sends written requests to dealers you approve.",', "homepage hero contains dealer-outreach claim"),
        ("and OTDZEN doesn't contact dealers.", "and OTDZEN handles dealer outreach.", "$19 Deal Check terms contain dealer-outreach claim"),
        ("and OTDZEN doesn't contact dealers.", "and OTDZEN doesn't contact dealers. " + APPROVED_PILOT_CLAUSE, "$19 Deal Check terms contain dealer-outreach claim"),
        (TERMS_ANCHOR, TERMS_ANCHOR + " OTDZEN emails your dealer for you.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " We reach out to dealerships on your behalf.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " You send counters, and OTDZEN emails dealers.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " OTDZEN contacts dealers so you don't have to.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " At no extra cost we email your dealer.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " OTDZEN prepares a counter for you and emails your dealer.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " At no extra cost dealer outreach is included.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " When you approve, we'll email your dealer.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " When you approve, we’re emailing your dealer.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " Once you approve, OTDZEN'll contact dealers.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " We send it to your dealer.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " We forward your counter to the dealer.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " We'll take the counter you approve and send it to your dealer.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " Once you approve, the app sends it to your dealer.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " We’ll handle messaging your dealer.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " We messaged the dealer for you.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " We send participating dealerships your approved counter.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " We contact your own dealer for you.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " We send your approved counter to the sales team at your dealership.", TERMS_FAILURE),
        # fail-closed: no "yourself"/"your own", so buyer-subject sentences are claims too
        (TERMS_ANCHOR, TERMS_ANCHOR + " You can email your dealer the counter.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " You send it to your dealer.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " You send your own counters, and OTDZEN emails dealers.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " You can send it yourself, or we email your dealer for you.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " We email you and your dealer.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " Your dealer is emailed once you approve.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " We send your dealer the counter.", TERMS_FAILURE),
        (TERMS_ANCHOR, TERMS_ANCHOR + " At no cost dealer outreach is included.", TERMS_FAILURE),
        ('(apply, not yet open).",', '(apply, not yet open). Email your dealer.",', "homepage hero contains dealer-outreach claim"),
    ],
    ids=[
        "hero contacts dealers", "hero clause rewritten", "hero sends requests", "terms outreach", "terms pilot clause",
        "terms emails dealer", "terms reach out on your behalf", "terms buyer clause then OTDZEN emails", "terms negation after verb",
        "terms unrelated negation", "terms object you then OTDZEN emails", "terms unrelated negation before noun",
        "terms we'll after you clause", "terms curly we're after you clause", "terms OTDZEN'll after you clause",
        "terms send it to dealer", "terms forward counter to dealer",
        "terms you approve then send to dealer", "terms once you approve app sends", "terms handle messaging dealer", "terms messaged dealer", "terms participating dealerships indirect object", "terms your own dealer", "terms sales team at dealership", "terms buyer email without yourself",
        "terms buyer send without yourself", "terms your own then OTDZEN emails", "terms yourself or we email",
        "terms email you and dealer", "terms passive emailed", "terms send dealer indirect object",
        "terms no cost before noun", "hero imperative email dealer",
    ],
)
def test_public_copy_guard_rejects_outreach_claims(public_copy_repo, anchor, replacement, expected):
    path = public_copy_repo / "apps/web/src/content/marketingCopy.ts"
    text = path.read_text()
    assert text.count(anchor) == 1
    path.write_text(text.replace(anchor, replacement, 1))
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not check.passed
    assert any(failure.startswith(expected) for failure in check.failures), check.failures


@pytest.mark.parametrize(
    "addition",
    [
        "You send counters to dealers yourself.",
        "No dealer outreach is included.",
        "Dealer outreach is not included.",
        "OTDZEN never emails your dealer.",
        "OTDZEN doesn’t contact dealers.",
        "You can download the counter and email your dealer yourself.",
        "We email you when your dealer responds.",
        "OTDZEN won't email your dealer.",
        "We never email your dealer on your behalf.",
        "We email your inbox when a dealer replies.",
        "Submit your dealer quote.",
    ],
)
def test_public_copy_guard_accepts_buyer_and_negated_outreach_statements(public_copy_repo, addition):
    path = public_copy_repo / "apps/web/src/content/marketingCopy.ts"
    text = path.read_text()
    assert text.count(TERMS_ANCHOR) == 1
    path.write_text(text.replace(TERMS_ANCHOR, TERMS_ANCHOR + " " + addition, 1))
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert check.passed, check.failures


def test_public_copy_guard_accepts_buyer_sent_counters_in_hero(public_copy_repo):
    path = public_copy_repo / "apps/web/src/content/marketingCopy.ts"
    text = path.read_text()
    anchor = '(apply, not yet open).",'
    assert text.count(anchor) == 1
    path.write_text(text.replace(anchor, '(apply, not yet open). You send counters to dealers yourself.",', 1))
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert check.passed, check.failures


def test_outreach_guard_scans_hero_fields_separately(public_copy_repo):
    path = public_copy_repo / "apps/web/src/content/marketingCopy.ts"
    text = path.read_text()
    anchor = "Accepted formats: PDF, screenshot, dealer email, worksheet, or pasted offer."
    assert text.count(anchor) == 1
    path.write_text(text.replace(anchor, "Accepted formats: we email your dealer.", 1))
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not check.passed
    assert any(failure.startswith("homepage hero contains dealer-outreach claim") for failure in check.failures), check.failures


RETIRED_OG_REF = "fbd8162:apps/web/public/og-image.png"


def _retired_og_image_bytes():
    try:
        result = subprocess.run(["git", "-C", str(REPO_ROOT), "show", RETIRED_OG_REF], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    data = result.stdout
    return data if result.returncode == 0 and data.startswith(b"\x89PNG\r\n\x1a\n") else None


def test_retired_og_image_pin_matches_git_object():
    data = _retired_og_image_bytes()
    if data is None:
        pytest.skip("fbd8162 og-image not in local git objects")
    digest = hashlib.sha256(data).hexdigest()
    assert digest == public_launch_conversion._RETIRED_OG_IMAGE_SHA256
    current = REPO_ROOT / "apps/web/public/og-image.png"
    assert digest != hashlib.sha256(current.read_bytes()).hexdigest()
    assert public_launch_conversion._png_pixel_sha256(data) == public_launch_conversion._RETIRED_OG_IMAGE_PIXEL_SHA256
    current_pixels = public_launch_conversion._png_pixel_sha256(current.read_bytes())
    assert current_pixels is not None
    assert current_pixels != public_launch_conversion._RETIRED_OG_IMAGE_PIXEL_SHA256


def _png_chunk(chunk_type, data):
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)


def _rechunk_png_with_metadata(data):
    ihdr = b""
    idat = []
    offset = 8
    while offset < len(data):
        (length,) = struct.unpack(">I", data[offset : offset + 4])
        chunk_type = data[offset + 4 : offset + 8]
        chunk = data[offset + 8 : offset + 8 + length]
        if chunk_type == b"IHDR":
            ihdr = chunk
        elif chunk_type == b"IDAT":
            idat.append(chunk)
        elif chunk_type == b"IEND":
            break
        offset += 12 + length
    return (
        data[:8]
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"tEXt", b"Comment\x00re-encoded")
        + _png_chunk(b"IDAT", b"".join(idat))
        + _png_chunk(b"IEND", b"")
    )


@pytest.mark.parametrize(
    "variant",
    [
        lambda data: data + b"\x00junk" * 64,
        _rechunk_png_with_metadata,
    ],
    ids=["appended", "metadata_rechunked"],
)
def test_public_copy_guard_rejects_retired_og_image_with_extra_bytes(public_copy_repo, monkeypatch, variant):
    og = public_copy_repo / "apps/web/public/og-image.png"
    data = _retired_og_image_bytes()
    if data is None:
        # Same fallback as above: pin the current file's pixel hash to prove the comparison fires.
        data = og.read_bytes()
        monkeypatch.setattr(public_launch_conversion, "_RETIRED_OG_IMAGE_PIXEL_SHA256", public_launch_conversion._png_pixel_sha256(data))
    mutated = variant(data)
    assert hashlib.sha256(mutated).hexdigest() != public_launch_conversion._RETIRED_OG_IMAGE_SHA256
    og.write_bytes(mutated)
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not check.passed
    assert "og-image.png is still the pre-#134 image" in check.failures


def test_public_copy_guard_accepts_current_og_image(public_copy_repo):
    og = public_copy_repo / "apps/web/public/og-image.png"
    og_failures = {"og-image.png is still the pre-#134 image", "og-image.png is not a readable PNG"}
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not og_failures & set(check.failures), check.failures
    og.write_bytes(og.read_bytes() + b"\x00junk" * 64)
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not og_failures & set(check.failures), check.failures


def test_public_copy_guard_rejects_unreadable_og_image(public_copy_repo):
    og = public_copy_repo / "apps/web/public/og-image.png"
    og.write_bytes(b"not a png")
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not check.passed
    assert "og-image.png is not a readable PNG" in check.failures


def test_public_copy_guard_rejects_retired_og_image(public_copy_repo, monkeypatch):
    og = public_copy_repo / "apps/web/public/og-image.png"
    data = _retired_og_image_bytes()
    if data is not None:
        og.write_bytes(data)
    else:
        # Fallback when the fbd8162 object is unavailable (e.g. shallow clone): pin the current
        # file's hash to prove the comparison fires on a match.
        monkeypatch.setattr(public_launch_conversion, "_RETIRED_OG_IMAGE_SHA256", hashlib.sha256(og.read_bytes()).hexdigest())
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not check.passed
    assert "og-image.png is still the pre-#134 image" in check.failures


def test_public_copy_guard_requires_og_image(public_copy_repo):
    og = public_copy_repo / "apps/web/public/og-image.png"
    og.unlink()
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not check.passed
    assert f"missing file: {og}" in check.failures


def test_homepage_hero_wording_guard_is_scoped_to_hero(monkeypatch):
    read_text = public_launch_conversion._read_text

    def changed_copy(path, failures):
        text = read_text(path, failures)
        if path.name == "marketingCopy.ts":
            text = text.replace('supportingLine: "Not a lead form.', 'supportingLine: "Autopilot negotiates haggle. Not a lead form.', 1)
        return text

    monkeypatch.setattr(public_launch_conversion, "_read_text", changed_copy)
    assert public_launch_conversion._check_homepage_sales_rewrite_copy(REPO_ROOT).passed


def test_clean_number_step_cannot_revert_to_autopilot_counters(monkeypatch):
    read_text = public_launch_conversion._read_text

    def changed_copy(path, failures):
        text = read_text(path, failures)
        if path.name == "marketingCopy.ts":
            text = text.replace('"Counters you send"', '"Autopilot counters"', 1)
        return text

    monkeypatch.setattr(public_launch_conversion, "_read_text", changed_copy)
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(REPO_ROOT)
    assert not check.passed
    assert "Clean Number steps must include Counters you send" in check.failures
    assert "Clean Number steps still promise Autopilot counters" in check.failures


PILOT_NOTE = public_launch_conversion._PILOT_STATUS_NOTE


def test_pilot_status_notes_pass_current_repo():
    check = public_launch_conversion._check_pilot_status_notes(REPO_ROOT)
    assert check.passed, check.failures


@pytest.mark.parametrize(
    "suffix,mutate,expected",
    [
        (
            "app/sample-teardown/page.tsx",
            lambda text: text.replace(PILOT_NOTE, ""),
            "sample teardown page is missing the pilot status note",
        ),
        (
            "components/PublicQuoteAuditWorkbench.tsx",
            lambda text: text.replace(PILOT_NOTE, ""),
            "post-audit workbench is missing the pilot status note",
        ),
        (
            "src/app/page.tsx",
            lambda text: text.replace('<p className="text-lg font-semibold">' + PILOT_NOTE + "</p>", ""),
            "homepage pilot availability banner is missing the pilot status note",
        ),
        (
            "components/PilotProgressPanel.tsx",
            lambda text: "".join(text.rpartition(PILOT_NOTE)[::2]),
            "pilot progress panel loaded state is missing the pilot status note",
        ),
        (
            "components/PilotProgressPanel.tsx",
            lambda text: text.replace(PILOT_NOTE, "", 1),
            "pilot progress panel load-error state is missing the pilot status note",
        ),
        (
            "app/sample-teardown/page.tsx",
            lambda text: text.replace(PILOT_NOTE, "{/* " + PILOT_NOTE + " */}"),
            "sample teardown page is missing the pilot status note",
        ),
    ],
    ids=["sample_teardown", "workbench", "homepage_banner", "panel_loaded", "panel_load_error", "commented_out"],
)
def test_pilot_status_note_removal_fails(monkeypatch, suffix, mutate, expected):
    read_text = public_launch_conversion._read_text
    mutated = []

    def changed_copy(path, failures):
        text = read_text(path, failures)
        if path.as_posix().endswith(suffix):
            changed = mutate(text)
            mutated.append(changed != text)
            text = changed
        return text

    monkeypatch.setattr(public_launch_conversion, "_read_text", changed_copy)
    check = public_launch_conversion._check_pilot_status_notes(REPO_ROOT)
    assert mutated and all(mutated)
    assert check.failures == [expected]
    assert not evaluate_public_launch_conversion(REPO_ROOT).passed


def test_public_launch_conversion_audit_passes_current_repo():
    report = evaluate_public_launch_conversion(REPO_ROOT)

    assert report.passed, {
        check.name: check.failures
        for check in report.checks
        if not check.passed
    }


def test_public_launch_conversion_keeps_clear_post_audit_ctas():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    post_audit_check = next(check for check in report.checks if check.name == "post_audit_conversion_path")

    assert post_audit_check.passed
    assert post_audit_check.details["save_audit_label_count"] >= 1


def test_public_launch_conversion_covers_mobile_audit_cta_upload_flow():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    mobile_check = next(check for check in report.checks if check.name == "public_audit_mobile_cta_upload_flow")

    assert mobile_check.passed
    assert mobile_check.details["h1_count"] == 1
    assert mobile_check.details["mobile_viewport_markers"] == ["375", "390", "430"]


def test_public_launch_conversion_uses_canonical_pricing_ctas():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    entrypoint_check = next(check for check in report.checks if check.name == "public_marketing_entrypoints")

    assert entrypoint_check.passed
    assert entrypoint_check.details["pricing_ctas"] == {
        "autopilot_buy": {
            "cta_label": "Apply for the $99 Texas pilot",
            "href": "/auth?mode=create&next=/app/requests/new",
        },
        "closing_shield_only": {
            "cta_label": "Review paperwork",
            "href": "/auth?mode=create&next=/app",
        },
        "deal_check_pass": {
            "cta_label": "Start deal check",
            "href": "/auth?mode=create&next=/app/requests/new",
        },
        "free_quote_audit": {
            "cta_label": "Audit my quote",
            "href": "/audit",
        },
    }


def test_public_launch_conversion_covers_full_public_path():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    path_check = next(check for check in report.checks if check.name == "public_conversion_path_smoke")

    assert path_check.passed
    assert path_check.details["routes"] == [
        "/",
        "/audit",
        "/app/requests/new?public_audit=...",
        "/app/requests/[id]",
    ]


def test_public_launch_conversion_requires_combined_autopilot_plan_prop():
    request_detail = (
        REPO_ROOT
        / "apps"
        / "web"
        / "src"
        / "app"
        / "app"
        / "requests"
        / "[id]"
        / "page.tsx"
    ).read_text(encoding="utf-8")

    assert "autopilot-outreach-plan" in request_detail
    assert "initialOutreachPlan={autopilotOutreachPlan}" in request_detail
    assert "initialAuthorization=" not in request_detail


def test_public_launch_conversion_covers_homepage_sales_rewrite_copy():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    rewrite_check = next(check for check in report.checks if check.name == "homepage_sales_rewrite_copy")

    assert rewrite_check.passed
    assert rewrite_check.details["h1_count"] == 1
    assert rewrite_check.details["deal_check_primary"] is True
    assert rewrite_check.details["render_binding_count"] >= 30
    assert rewrite_check.details["required_marker_count"] >= 20


def test_public_launch_conversion_copy_guardrails_hold():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    guardrail_check = next(check for check in report.checks if check.name == "public_launch_copy_guardrails")

    assert guardrail_check.passed
    assert guardrail_check.details["forbidden_phrase_count"] >= 10
    assert guardrail_check.details["deal_check_required_phrase_count"] == 3


def test_public_launch_conversion_covers_growth_funnel_hardening():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    growth_check = next(check for check in report.checks if check.name == "growth_funnel_hardening")

    assert growth_check.passed
    assert growth_check.details["pricing_package_count"] >= 4
    assert growth_check.details["allowed_growth_property_count"] == 26


def test_public_launch_conversion_covers_meta_pixel_base_code():
    layout = (REPO_ROOT / "apps" / "web" / "src" / "app" / "layout.tsx").read_text(encoding="utf-8")
    component = (REPO_ROOT / "apps" / "web" / "src" / "components" / "MetaPixel.tsx").read_text(encoding="utf-8")
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    render_yaml = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")

    assert "<MetaPixel />" in layout
    assert "NEXT_PUBLIC_META_PIXEL_ID=" in env_example
    assert "NEXT_PUBLIC_META_PIXEL_ID" in render_yaml
    assert "1051729634182882" in render_yaml
    assert 'DEFAULT_META_PIXEL_ID = "1051729634182882"' in component
    assert "connect.facebook.net/en_US/fbevents.js" in component
    assert "fbq('init', '${metaPixelId}')" in component
    assert "fbq('track', 'PageView')" in component
    assert "trackGrowthEvent" not in component


def test_public_launch_conversion_covers_wow_funnel_public_pages():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    wow_check = next(check for check in report.checks if check.name == "wow_funnel_public_pages")

    assert wow_check.passed
    assert wow_check.details["route_count"] == 3
    assert wow_check.details["h1_counts"] == {
        "/sample-teardown": 1,
        "/dealer-fee-checker": 1,
        "/out-the-door-price-calculator": 1,
    }
    assert wow_check.details["analytics_event_count"] == 17


def test_public_launch_conversion_copy_guardrails_ignore_route_segments():
    request_page = REPO_ROOT / "apps" / "web" / "src" / "app" / "app" / "requests" / "new" / "page.tsx"
    assert "/api/vehicle-catalog/models" in request_page.read_text(encoding="utf-8")

    report = evaluate_public_launch_conversion(REPO_ROOT)
    guardrail_check = next(check for check in report.checks if check.name == "public_launch_copy_guardrails")

    assert guardrail_check.passed
    assert not any("/api/vehicle-catalog/models" in failure for failure in guardrail_check.failures)


def test_public_launch_conversion_covers_founding_interest_capture():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    interest_check = next(check for check in report.checks if check.name == "founding_interest_capture")

    assert interest_check.passed
    assert interest_check.details == {
        "route": "/api/launch-interest",
        "event_name": "launch_interest_submitted",
    }


def test_public_launch_conversion_covers_founding_interest_operator_visibility():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    visibility_check = next(check for check in report.checks if check.name == "founding_interest_operator_visibility")

    assert visibility_check.passed
    assert visibility_check.details == {
        "route": "/api/admin/launch-interest/summary",
        "privacy": "masked-email-redacted-location",
    }
