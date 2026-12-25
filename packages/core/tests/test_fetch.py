"""fetch_blank tests (dev plan sections 5, 7, 11).

Everything here runs OFFLINE via file:// URLs or a monkeypatched urlopen,
except the single @pytest.mark.network test at the bottom, which performs
one real download from irs.gov and skips gracefully when unreachable.
Blank PDFs are never committed: fixtures are synthetic bytes in tmp_path.
"""

from __future__ import annotations

import hashlib
import http.client
import io
import os
import ssl
import urllib.error
import urllib.request
from pathlib import Path

import certifi
import pytest

from taxfill_core import fetch as fetch_mod
from taxfill_core.fetch import (
    CACHE_DIR_ENV,
    FetchError,
    OfflineFetchError,
    RefusedFetchError,
    cached_blank_path,
    compute_sha256,
    default_cache_dir,
    fetch_blank,
    fetch_pack_blank,
    seed_blank,
)

PDF_BYTES = b"%PDF-1.7\n% synthetic taxfill fixture, not a real form\n%%EOF\n"
PDF_BYTES_V2 = b"%PDF-1.7\n% synthetic taxfill fixture REVISION TWO\n%%EOF\n"


@pytest.fixture
def source(tmp_path: Path) -> Path:
    src = tmp_path / "source" / "f0000.pdf"
    src.parent.mkdir(parents=True)
    src.write_bytes(PDF_BYTES)
    return src


@pytest.fixture
def cache(tmp_path: Path) -> Path:
    return tmp_path / "cache"


# --- download, cache, atomicity ------------------------------------------------


def test_fetch_downloads_to_cache_and_returns_path(source: Path, cache: Path):
    path = fetch_blank(source.as_uri(), cache_dir=cache)
    assert path.parent == cache
    assert path.read_bytes() == PDF_BYTES
    assert path.name.endswith("_f0000.pdf")  # deterministic per-URL name


def test_fetch_is_deterministic_per_url(source: Path, cache: Path):
    first = fetch_blank(source.as_uri(), cache_dir=cache)
    second = fetch_blank(source.as_uri(), cache_dir=cache)
    assert first == second


def test_cache_hit_skips_the_network_entirely(source: Path, cache: Path, monkeypatch):
    cached = fetch_blank(source.as_uri(), cache_dir=cache)
    url = source.as_uri()
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("network touched on cache hit")),
    )
    assert fetch_blank(url, cache_dir=cache) == cached
    # And with the matching digest pinned, still no network needed (the
    # harness relies on this to run from a pre-populated cache offline).
    assert fetch_blank(url, sha256=compute_sha256(cached), cache_dir=cache) == cached


def test_force_redownloads(source: Path, cache: Path):
    path = fetch_blank(source.as_uri(), cache_dir=cache)
    source.write_bytes(PDF_BYTES_V2)
    assert fetch_blank(source.as_uri(), cache_dir=cache).read_bytes() == PDF_BYTES  # cache hit
    assert fetch_blank(source.as_uri(), cache_dir=cache, force=True) == path
    assert path.read_bytes() == PDF_BYTES_V2


def test_stale_cache_entry_is_redownloaded_when_digest_pinned(source: Path, cache: Path):
    path = fetch_blank(source.as_uri(), cache_dir=cache)
    path.write_bytes(PDF_BYTES_V2)  # simulate a stale/corrupt cache entry
    refreshed = fetch_blank(
        source.as_uri(), sha256=hashlib.sha256(PDF_BYTES).hexdigest(), cache_dir=cache
    )
    assert refreshed == path
    assert refreshed.read_bytes() == PDF_BYTES


def test_no_tmp_files_left_behind(source: Path, cache: Path):
    fetch_blank(source.as_uri(), cache_dir=cache)
    leftovers = [p for p in cache.iterdir() if ".tmp-" in p.name]
    assert leftovers == []


# --- sha256 verification ---------------------------------------------------------


def test_sha256_match_passes(source: Path, cache: Path):
    digest = hashlib.sha256(PDF_BYTES).hexdigest()
    path = fetch_blank(source.as_uri(), sha256=digest, cache_dir=cache)
    assert compute_sha256(path) == digest


def test_sha256_accepts_uppercase_digest(source: Path, cache: Path):
    digest = hashlib.sha256(PDF_BYTES).hexdigest().upper()
    assert fetch_blank(source.as_uri(), sha256=digest, cache_dir=cache).is_file()


def test_sha256_mismatch_quarantines_and_explains_freshness(source: Path, cache: Path):
    wrong = "0" * 64
    with pytest.raises(FetchError) as exc:
        fetch_blank(source.as_uri(), sha256=wrong, cache_dir=cache)
    message = str(exc.value)
    assert wrong in message  # expected digest
    assert hashlib.sha256(PDF_BYTES).hexdigest() in message  # actual digest
    assert "revision" in message  # freshness protocol
    assert "page 1" in message  # render-and-read instruction
    # The bad download never lands under the verified cache name…
    verified = [p for p in cache.iterdir() if p.suffix == ".pdf" and ".unverified" not in p.name]
    assert verified == []
    # …but IS quarantined so the author can render page 1 and read the year.
    quarantined = [p for p in cache.iterdir() if p.name.endswith(".unverified")]
    assert len(quarantined) == 1 and quarantined[0].read_bytes() == PDF_BYTES


def test_placeholder_sha256_is_refused_prescriptively(source: Path, cache: Path):
    with pytest.raises(ValueError) as exc:
        fetch_blank(source.as_uri(), sha256="...", cache_dir=cache)
    message = str(exc.value)
    assert "placeholder" in message
    assert "compute_sha256" in message
    assert not cache.exists()  # refused before any download


def test_malformed_sha256_is_refused(source: Path, cache: Path):
    with pytest.raises(ValueError, match=r"not a 64-character hex"):
        fetch_blank(source.as_uri(), sha256="abc123", cache_dir=cache)


def test_compute_sha256_matches_hashlib(tmp_path: Path):
    blob = tmp_path / "blob.bin"
    blob.write_bytes(b"taxfill" * 100_000)  # multi-chunk read path
    assert compute_sha256(blob) == hashlib.sha256(b"taxfill" * 100_000).hexdigest()


# --- prescriptive failure modes ---------------------------------------------------


def test_unsupported_scheme_is_rejected(cache: Path):
    with pytest.raises(ValueError, match=r"unsupported URL scheme 'ftp'"):
        fetch_blank("ftp://example.gov/f0000.pdf", cache_dir=cache)


def test_non_gov_host_is_refused(cache: Path):
    # The only outbound request is the blank download — a non-government host must be refused
    # before any network call ("outbound only to official .gov" guarantee; blocks SSRF).
    with pytest.raises(ValueError, match="official US government hosts"):
        fetch_blank("https://evil.example.com/form.pdf", cache_dir=cache)


def test_bare_us_host_is_refused_but_state_gov_us_is_not_host_blocked(cache: Path, monkeypatch):
    # .us is an OPEN registry — a bare second-level .us host (anyone can buy evil.us)
    # must be refused. The state-government namespace (*.state.<xx>.us) passes the host
    # gate (the download itself is stubbed to fail afterwards, proving we got past it).
    with pytest.raises(ValueError, match="official US government hosts"):
        fetch_blank("https://evil.us/form.pdf", cache_dir=cache)

    def _no_network(url, timeout):
        raise OfflineFetchError("host gate passed; network stubbed")

    monkeypatch.setattr("taxfill_core.fetch._download", _no_network)
    with pytest.raises(OfflineFetchError, match="host gate passed"):
        fetch_blank("https://www.revenue.state.mn.us/form.pdf", cache_dir=cache)


def test_js4d_nm_trds_document_host_is_allowed_only_with_a_pinned_digest(cache: Path, monkeypatch):
    # NM TRD serves its forms from an AWS API-gateway host (tax.newmexico.gov's forms table loads from it). It passes
    # the host gate only with the pack's pinned sha256; a look-alike gateway host never does.
    url = "https://klvg4oyd4j.execute-api.us-west-2.amazonaws.com/prod/PublicFiles/x/y/2023pit-1.pdf"
    with pytest.raises(ValueError, match="without a pinned sha256"):
        fetch_blank(url, cache_dir=cache)

    def _no_network(url, timeout):
        raise OfflineFetchError("host gate passed; network stubbed")

    monkeypatch.setattr("taxfill_core.fetch._download", _no_network)
    with pytest.raises(OfflineFetchError, match="host gate passed"):
        fetch_blank(url, sha256="0" * 63 + "1", cache_dir=cache)
    with pytest.raises(ValueError, match="official US government hosts"):
        fetch_blank("https://evil1234.execute-api.us-west-2.amazonaws.com/prod/f.pdf", sha256="0" * 63 + "1", cache_dir=cache)


def test_non_pdf_content_is_rejected(tmp_path: Path, cache: Path):
    page = tmp_path / "f0000.pdf"
    page.write_bytes(b"<html><body>404 not found</body></html>")
    with pytest.raises(FetchError, match=r"not a PDF.*source_url"):
        fetch_blank(page.as_uri(), cache_dir=cache)
    assert not cache.exists()  # nothing cached


def test_offline_error_is_prescriptive(cache: Path, monkeypatch):
    def offline(*args, **kwargs):
        raise urllib.error.URLError(OSError("Network is unreachable"))

    monkeypatch.setattr(urllib.request, "urlopen", offline)
    with pytest.raises(OfflineFetchError) as exc:
        fetch_blank("https://www.irs.gov/pub/irs-pdf/f8843.pdf", cache_dir=cache)
    message = str(exc.value)
    assert "unreachable" in message
    assert "pre-populate" in message  # the offline escape hatch


APPLE = "/private/etc/ssl/cert.pem"


def _python_with(monkeypatch, *, platform="darwin", cafile=None, capath=None, named=None):
    """A Python with these certificates of its own, and SSL_CERT_FILE as the user set it."""
    paths = ssl.get_default_verify_paths()._replace(cafile=cafile, capath=capath)
    monkeypatch.setattr(fetch_mod.sys, "platform", platform)
    monkeypatch.setattr(fetch_mod.ssl, "get_default_verify_paths", lambda: paths)
    # setenv first: monkeypatch then restores the variable however the code under test leaves it.
    monkeypatch.setenv("SSL_CERT_FILE", named or "")
    if named is None:
        monkeypatch.delenv("SSL_CERT_FILE")


@pytest.mark.parametrize("python", [{}, {"cafile": APPLE}, {"platform": "linux"}, {"platform": "win32"}])
def test_a_download_brings_certificates_where_python_lacks_them(python, source, cache, monkeypatch):
    _python_with(monkeypatch, **python)
    fetch_blank(source.as_uri(), cache_dir=cache)
    assert os.environ["SSL_CERT_FILE"] == certifi.where()


@pytest.mark.parametrize("python", [
    {"cafile": "/opt/homebrew/etc/openssl@3/cert.pem"},
    {"platform": "linux", "cafile": "/etc/ssl/cert.pem"},   # a distribution keeps this one up to date
    {"platform": "linux", "capath": "/usr/lib/ssl/certs"},
    {"cafile": APPLE, "named": APPLE},
    {"named": "/company.pem"},
])
def test_certificates_that_are_kept_up_or_chosen_stay(python, monkeypatch):
    _python_with(monkeypatch, **python)
    fetch_mod.ensure_certificates()
    assert os.environ.get("SSL_CERT_FILE") == python.get("named")


@pytest.mark.parametrize("download", ["pack", "no pack"])
def test_a_certificate_that_cannot_be_checked_is_not_called_a_missing_network(download, cache, monkeypatch):
    tries = []

    def unchecked(*args, **kwargs):
        tries.append(1)
        raise urllib.error.URLError(ssl.SSLCertVerificationError(1, "certificate verify failed"))

    monkeypatch.setattr(urllib.request, "urlopen", unchecked)
    monkeypatch.setattr(fetch_mod, "_unmapped_open", unchecked)
    url = "https://www.irs.gov/pub/irs-pdf/f8843.pdf"
    with pytest.raises(OfflineFetchError) as exc:
        fetch_blank(url, cache_dir=cache) if download == "pack" else fetch_mod._unmapped_download(url, 5.0)
    message = str(exc.value)
    assert "certificate could not be checked" in message and "SSL_CERT_FILE" in message
    assert "unreachable" not in message
    assert len(tries) == 1  # the answer stays the same


def test_http_404_points_at_official_url_patterns(cache: Path, monkeypatch):
    def not_found(*args, **kwargs):
        raise urllib.error.HTTPError(
            "https://www.irs.gov/pub/irs-prior/f8843--1999.pdf", 404, "Not Found", None, io.BytesIO()
        )

    monkeypatch.setattr(urllib.request, "urlopen", not_found)
    with pytest.raises(FetchError) as exc:
        fetch_blank("https://www.irs.gov/pub/irs-prior/f8843--1999.pdf", cache_dir=cache)
    message = str(exc.value)
    assert "404" in message
    assert "irs-prior/<file>--<year>.pdf" in message
    assert "source_url" in message
    assert not isinstance(exc.value, OfflineFetchError)  # 404 is NOT an offline condition


def test_http_403_suggests_retry(cache: Path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise urllib.error.HTTPError(
            "https://www.irs.gov/pub/irs-pdf/f8843.pdf", 403, "Forbidden", None, io.BytesIO()
        )

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    with pytest.raises(FetchError, match=r"403.*retry"):
        fetch_blank("https://www.irs.gov/pub/irs-pdf/f8843.pdf", cache_dir=cache)


def test_cached_copy_survives_offline(source: Path, cache: Path, monkeypatch):
    digest = hashlib.sha256(PDF_BYTES).hexdigest()
    cached = fetch_blank(source.as_uri(), sha256=digest, cache_dir=cache)
    url = source.as_uri()

    def offline(*args, **kwargs):
        raise urllib.error.URLError(OSError("Network is unreachable"))

    monkeypatch.setattr(urllib.request, "urlopen", offline)
    assert fetch_blank(url, sha256=digest, cache_dir=cache) == cached


# --- default cache directory ------------------------------------------------------


def test_default_cache_dir_env_override(tmp_path: Path, monkeypatch):
    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / "elsewhere"))
    assert default_cache_dir() == tmp_path / "elsewhere"


def test_default_cache_dir_is_repo_dot_cache_blanks(monkeypatch):
    monkeypatch.delenv(CACHE_DIR_ENV, raising=False)
    repo_root = Path(__file__).resolve().parents[3]
    assert default_cache_dir() == repo_root / ".cache" / "blanks"


# --- the one real-network test ------------------------------------------------------


@pytest.mark.network
def test_fetch_blank_downloads_a_real_irs_form(tmp_path: Path):
    """One real download from the official URL pattern (skips offline)."""
    url = "https://www.irs.gov/pub/irs-pdf/f8843.pdf"
    try:
        path = fetch_blank(url, cache_dir=tmp_path, force=True)
    except OfflineFetchError as exc:
        pytest.skip(f"network unreachable: {exc}")
    data = path.read_bytes()
    assert data.startswith(b"%PDF")
    assert len(data) > 20_000  # a real multi-page IRS form, not an error stub
    assert compute_sha256(path) == hashlib.sha256(data).hexdigest()


# --- JEa: the public offline lookup ------------------------------------------------


def test_cached_blank_path_finds_only_a_matching_cached_blank_and_never_downloads(source, cache, monkeypatch):
    url = source.as_uri()
    digest = hashlib.sha256(PDF_BYTES).hexdigest()
    assert cached_blank_path(url, digest, cache_dir=cache) is None          # nothing cached yet: no download
    got = fetch_blank(url, sha256=digest, cache_dir=cache)
    assert cached_blank_path(url, digest, cache_dir=cache) == got
    assert cached_blank_path(url, digest.upper(), cache_dir=cache) == got  # the digest's case does not matter
    assert cached_blank_path(url, hashlib.sha256(PDF_BYTES_V2).hexdigest(), cache_dir=cache) is None  # a stale pin
    monkeypatch.setenv(CACHE_DIR_ENV, str(cache))
    assert cached_blank_path(url, digest) == got                            # the default cache honours the env


# --- JS1b: the 401/403 remedies — a digest-verified Wayback mirror, and a hand-seeded blank ---------------------------

OFFICIAL = "https://www.mass.gov/doc/2099-form-0-demo-return/download"
MIRROR = f"https://web.archive.org/web/20990101000000id_/{OFFICIAL}"


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _refusing_host(served: dict[str, bytes], seen: list[str]):
    """urlopen that answers 403 for the official host and serves ``served`` for anything else."""
    def urlopen(request, timeout=None):
        url = request.full_url
        seen.append(url)
        if url == OFFICIAL:
            raise urllib.error.HTTPError(url, 403, "Forbidden", None, io.BytesIO())
        if url not in served:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, io.BytesIO())
        return _Response(served[url])
    return urlopen


def test_js1b_a_403_falls_back_to_the_digest_verified_mirror(cache: Path, monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(urllib.request, "urlopen", _refusing_host({MIRROR: PDF_BYTES}, seen))
    digest = hashlib.sha256(PDF_BYTES).hexdigest()
    path = fetch_blank(OFFICIAL, sha256=digest, cache_dir=cache, mirrors=[MIRROR])
    assert seen == [OFFICIAL, MIRROR]                          # the official host first, the mirror only on its 403
    assert path.read_bytes() == PDF_BYTES
    assert cached_blank_path(OFFICIAL, digest, cache_dir=cache) == path   # cached under the OFFICIAL url
    assert fetch_blank(OFFICIAL, sha256=digest, cache_dir=cache) == path  # later fetches are cache hits
    assert seen == [OFFICIAL, MIRROR]


def test_js1b_a_mirror_serving_other_bytes_fails_closed(cache: Path, monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", _refusing_host({MIRROR: PDF_BYTES_V2}, []))
    digest = hashlib.sha256(PDF_BYTES).hexdigest()
    with pytest.raises(FetchError, match="refusing it") as exc:
        fetch_blank(OFFICIAL, sha256=digest, cache_dir=cache, mirrors=[MIRROR])
    assert not isinstance(exc.value, OfflineFetchError)
    assert not cache.exists() or not any(cache.iterdir())      # nothing cached, not even a quarantine copy


def test_js1b_a_mirror_is_never_used_without_a_digest_or_off_its_own_url(cache: Path, monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(urllib.request, "urlopen", _refusing_host({MIRROR: PDF_BYTES}, seen))
    with pytest.raises(FetchError, match="only digest-verified"):
        fetch_blank(OFFICIAL, cache_dir=cache, mirrors=[MIRROR])
    other = "https://web.archive.org/web/20990101000000id_/https://www.mass.gov/doc/another/download"
    with pytest.raises(ValueError, match="refusing mirror"):
        fetch_blank(OFFICIAL, sha256=hashlib.sha256(PDF_BYTES).hexdigest(), cache_dir=cache, mirrors=[other])
    assert MIRROR not in seen


def test_js1b_the_403_message_names_both_remedies(cache: Path, monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", _refusing_host({}, []))
    with pytest.raises(RefusedFetchError) as exc:
        fetch_blank(OFFICIAL, cache_dir=cache)
    assert "mirror_urls" in str(exc.value) and f"taxfill seed-blank <saved.pdf> --url {OFFICIAL}" in str(exc.value)


def test_js1b_fetch_pack_blank_passes_the_packs_mirrors(cache: Path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(urllib.request, "urlopen", _refusing_host({MIRROR: PDF_BYTES}, []))
    pack = SimpleNamespace(source_url=OFFICIAL, pdf_sha256=hashlib.sha256(PDF_BYTES).hexdigest(), mirror_urls=[MIRROR])
    assert fetch_pack_blank(pack, cache_dir=cache).read_bytes() == PDF_BYTES


def test_js1b_seed_blank_caches_only_the_pinned_bytes(tmp_path: Path, cache: Path):
    saved = tmp_path / "saved.pdf"
    saved.write_bytes(PDF_BYTES)
    digest = hashlib.sha256(PDF_BYTES).hexdigest()
    path = seed_blank(saved, OFFICIAL, digest, cache_dir=cache)
    assert cached_blank_path(OFFICIAL, digest, cache_dir=cache) == path
    with pytest.raises(FetchError, match="a different revision"):
        seed_blank(saved, OFFICIAL, hashlib.sha256(PDF_BYTES_V2).hexdigest(), cache_dir=tmp_path / "other")
    assert not (tmp_path / "other").exists()
    page = tmp_path / "page.html"
    page.write_bytes(b"<html>Access denied</html>")
    with pytest.raises(FetchError, match="not a PDF"):
        seed_blank(page, OFFICIAL, digest, cache_dir=cache)


# --- JK2: transient failures are retried; refusals and 404 are not ---------------------------------------------------


@pytest.fixture(autouse=True)
def sleeps(monkeypatch) -> list[float]:
    """Every delay _download would have slept, recorded instead — the retries are instant under test."""
    recorded: list[float] = []
    monkeypatch.setattr("taxfill_core.fetch._sleep", recorded.append)
    return recorded


def _answers(script: list, seen: list[str]):
    """urlopen that pops the next scripted answer: an exception instance to raise, or bytes to serve."""
    def urlopen(request, timeout=None):
        seen.append(request.full_url)
        answer = script.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return _Response(answer)
    return urlopen


def _http(code: int, reason: str, headers: dict | None = None) -> urllib.error.HTTPError:
    import email.message  # noqa: PLC0415
    msg = email.message.Message()
    for k, v in (headers or {}).items():
        msg[k] = v
    return urllib.error.HTTPError(OFFICIAL, code, reason, msg, io.BytesIO())


def test_jk2_a_429_then_200_succeeds_after_one_backoff(cache: Path, monkeypatch, sleeps):
    seen: list[str] = []
    monkeypatch.setattr(urllib.request, "urlopen", _answers([_http(429, "Too Many Requests"), PDF_BYTES], seen))
    path = fetch_blank(OFFICIAL, cache_dir=cache)
    assert path.read_bytes() == PDF_BYTES
    assert seen == [OFFICIAL, OFFICIAL]
    assert sleeps == [2.0]


def test_jk2_a_503_then_a_timeout_then_200_uses_both_backoffs(cache: Path, monkeypatch, sleeps):
    seen: list[str] = []
    script = [_http(503, "Service Unavailable"), urllib.error.URLError(TimeoutError("timed out")), PDF_BYTES]
    monkeypatch.setattr(urllib.request, "urlopen", _answers(script, seen))
    assert fetch_blank(OFFICIAL, cache_dir=cache).read_bytes() == PDF_BYTES
    assert seen == [OFFICIAL] * 3
    assert sleeps == [2.0, 6.0]


def test_jk2_three_5xx_answers_fail_as_an_http_error_naming_the_attempts(cache: Path, monkeypatch, sleeps):
    seen: list[str] = []
    monkeypatch.setattr(urllib.request, "urlopen", _answers([_http(503, "Service Unavailable")] * 3, seen))
    with pytest.raises(FetchError, match=r"HTTP 503 .*3 attempts") as exc:
        fetch_blank(OFFICIAL, cache_dir=cache)
    assert not isinstance(exc.value, (OfflineFetchError, RefusedFetchError))
    assert seen == [OFFICIAL] * 3 and sleeps == [2.0, 6.0]
    assert not cache.exists()


def test_jk2_three_connection_failures_are_offline_after_three_attempts(cache: Path, monkeypatch, sleeps):
    seen: list[str] = []
    script = [urllib.error.URLError(ConnectionRefusedError(111, "Connection refused")), ConnectionResetError("reset"),
              urllib.error.URLError(OSError("Network is unreachable"))]
    monkeypatch.setattr(urllib.request, "urlopen", _answers(script, seen))
    with pytest.raises(OfflineFetchError, match="after 3 attempts"):
        fetch_blank(OFFICIAL, cache_dir=cache)
    assert seen == [OFFICIAL] * 3 and sleeps == [2.0, 6.0]


@pytest.mark.parametrize(("retry_after", "expected"), [("5", 5.0), ("120", 30.0), ("0", 0.0),
                                                       ("Wed, 21 Oct 2026 07:28:00 GMT", 2.0), ("nan", 2.0), ("inf", 2.0), ("-inf", 2.0)])
def test_jk2_retry_after_is_honoured_up_to_the_cap(cache: Path, monkeypatch, sleeps, retry_after, expected):
    script = [_http(429, "Too Many Requests", {"Retry-After": retry_after}), PDF_BYTES]
    monkeypatch.setattr(urllib.request, "urlopen", _answers(script, []))
    fetch_blank(OFFICIAL, cache_dir=cache)
    assert sleeps == [expected]


@pytest.mark.parametrize(("code", "reason", "error"), [(403, "Forbidden", RefusedFetchError), (401, "Unauthorized", RefusedFetchError),
                                                       (404, "Not Found", FetchError)])
def test_jk2_a_refusal_or_a_404_is_never_retried(cache: Path, monkeypatch, sleeps, code, reason, error):
    seen: list[str] = []
    monkeypatch.setattr(urllib.request, "urlopen", _answers([_http(code, reason), PDF_BYTES], seen))
    with pytest.raises(error, match=str(code)):
        fetch_blank(OFFICIAL, cache_dir=cache)
    assert seen == [OFFICIAL] and sleeps == []


def test_a_cut_off_or_foreign_answer_counts_as_a_lost_connection(cache: Path, monkeypatch, sleeps):
    """A hotel's login page or a proxy can answer something that is no HTTP, or stop halfway."""
    seen: list[str] = []
    broken = [http.client.IncompleteRead(b"%PDF-1.7", 992), http.client.BadStatusLine("ZZ-secret-ZZ")]
    monkeypatch.setattr("taxfill_core.fetch.urllib.request.urlopen", _answers([*broken, PDF_BYTES], seen))
    assert fetch_blank(OFFICIAL, cache_dir=cache).read_bytes() == PDF_BYTES and sleeps == [2.0, 6.0]
    monkeypatch.setattr("taxfill_core.fetch.urllib.request.urlopen", _answers([broken[0], broken[1], broken[1]], seen))
    with pytest.raises(OfflineFetchError, match="BadStatusLine.*after 3 attempts") as caught:
        fetch_blank(OFFICIAL, cache_dir=cache, force=True)
    assert "ZZ-secret-ZZ" not in str(caught.value) and len(seen) == 6


def test_jk2_a_file_url_is_never_retried(tmp_path: Path, cache: Path, sleeps):
    with pytest.raises(OfflineFetchError):
        fetch_blank((tmp_path / "missing.pdf").as_uri(), cache_dir=cache)
    assert sleeps == []


def test_jk2_a_rate_limited_mirror_gets_the_retries_after_the_official_403(cache: Path, monkeypatch, sleeps):
    seen: list[str] = []
    forbidden = urllib.error.HTTPError(OFFICIAL, 403, "Forbidden", None, io.BytesIO())
    too_many = urllib.error.HTTPError(MIRROR, 429, "Too Many Requests", None, io.BytesIO())
    monkeypatch.setattr(urllib.request, "urlopen", _answers([forbidden, too_many, PDF_BYTES], seen))
    digest = hashlib.sha256(PDF_BYTES).hexdigest()
    path = fetch_blank(OFFICIAL, sha256=digest, cache_dir=cache, mirrors=[MIRROR])
    assert path.read_bytes() == PDF_BYTES
    assert seen == [OFFICIAL, MIRROR, MIRROR]  # the 403 once (no retry), the mirror's 429 retried
    assert sleeps == [2.0]


def test_jk2_a_mirror_refused_three_times_reports_the_attempts(cache: Path, monkeypatch, sleeps):
    seen: list[str] = []
    forbidden = urllib.error.HTTPError(OFFICIAL, 403, "Forbidden", None, io.BytesIO())
    refused = [urllib.error.URLError(ConnectionRefusedError(111, "Connection refused")) for _ in range(3)]
    monkeypatch.setattr(urllib.request, "urlopen", _answers([forbidden, *refused], seen))
    with pytest.raises(FetchError, match=r"Every mirror failed too: .*after 3 attempts"):
        fetch_blank(OFFICIAL, sha256=hashlib.sha256(PDF_BYTES).hexdigest(), cache_dir=cache, mirrors=[MIRROR])
    assert seen == [OFFICIAL, MIRROR, MIRROR, MIRROR] and sleeps == [2.0, 6.0]
