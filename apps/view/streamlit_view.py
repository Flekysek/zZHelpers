from __future__ import annotations

import base64
import io
import os

import requests
import streamlit as st

from zzhelpers.io import fmt_bytes, safe_filename


API_BASE = (os.getenv("ZZHELPERS_API_BASE") or "http://127.0.0.1:5000").rstrip("/")


def _api_url(path: str) -> str:
    if not path.startswith("/"):
        path = "/" + path
    return API_BASE + path


def _extract_filename_from_cd(content_disposition: str | None, fallback: str) -> str:
    if not content_disposition:
        return fallback
    m = __import__("re").search(r'filename="([^"]+)"', content_disposition)
    if m and m.group(1):
        return m.group(1)
    return fallback


def _health_badge() -> None:
    col1, col2 = st.columns([1, 3])
    with col1:
        st.caption("API")
    with col2:
        try:
            r = requests.get(_api_url("/api/health"), timeout=1.5)
            if r.ok and (r.text or "").strip().lower() == "ok":
                st.success(f"Běží: {API_BASE}", icon=None)
            else:
                st.error(f"Neběží / špatná odpověď: {API_BASE}", icon=None)
        except Exception:
            st.error(f"Nedostupné: {API_BASE}", icon=None)


def _section_header(title: str, subtitle: str) -> None:
    st.title(title)
    st.caption(subtitle)


def _render_blobs(blobs: list, *, key_prefix: str) -> None:
    for b in blobs:
        idx = b.get("index", 0)
        ext = b.get("ext") or "txt"
        mime = "application/xml" if ext == "xml" else "text/plain"
        st.markdown(
            f"**Příloha {idx + 1}** — `{b.get('tag')}`, typ `{b.get('typ') or 'neuvedeno'}`, "
            f"{fmt_bytes(b.get('size') or 0)}"
        )

        raw_text = b.get("text")
        pretty_text = b.get("pretty")
        if b.get("pretty_error"):
            st.warning(b["pretty_error"])

        shown = pretty_text or raw_text
        if shown is None:
            st.info("Obsah není text — stáhni ho jako soubor.")
        else:
            st.text_area(
                "Náhled (naformátováno)" if pretty_text else "Náhled",
                value=shown,
                height=320,
                key=f"{key_prefix}_ta_{idx}",
            )

        col1, col2, col3 = st.columns(3)
        with col1:
            if raw_text is not None:
                st.download_button(
                    f"Stáhnout původní .{ext}",
                    data=raw_text.encode("utf-8"),
                    file_name=f"priloha{idx + 1}.{ext}",
                    mime=mime,
                    use_container_width=True,
                    key=f"{key_prefix}_raw_{idx}",
                )
        with col2:
            if pretty_text:
                st.download_button(
                    f"Stáhnout naformátované .{ext}",
                    data=pretty_text.encode("utf-8"),
                    file_name=f"priloha{idx + 1}_formatovane.{ext}",
                    mime=mime,
                    use_container_width=True,
                    key=f"{key_prefix}_pretty_{idx}",
                )
        with col3:
            st.download_button(
                "Stáhnout binárně",
                data=base64.b64decode(b.get("data_b64") or ""),
                file_name=f"priloha{idx + 1}.{ext}",
                mime="application/octet-stream",
                use_container_width=True,
                key=f"{key_prefix}_bin_{idx}",
            )


def page_convert() -> None:
    _section_header("Convert", "Převod Base64 na soubor a vytažení příloh z DASTA obálky.")

    tab_bin, tab_dasta, tab_text = st.tabs(["⊞ Base64 → soubor", "⊡ DASTA → XML", "⧉ Z textu"])

    with tab_bin:
        out = st.radio(
            "Formát výstupu",
            ["pdf", "png", "jpg", "jpeg"],
            horizontal=True,
            format_func=str.upper,
            key="conv_out",
        )
        b64 = st.text_area(
            "Base64 řetězec",
            height=180,
            placeholder="Vlož base64 řetězec nebo data URL…",
            key="conv_b64",
        )
        filename = st.text_input("Název souboru (bez přípony)", value="zZToolExport", key="conv_name")

        mime_map = {
            "pdf": "application/pdf",
            "png": "image/png",
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
        }

        if st.button("Připravit ke stažení", type="primary", use_container_width=True, key="conv_btn"):
            try:
                fname = safe_filename(filename, default="zZToolExport")
                r = requests.post(
                    _api_url("/api/convert/base64"),
                    json={"b64": b64, "out": out, "filename": fname},
                    timeout=20,
                )
                if not r.ok:
                    raise ValueError((r.text or "").strip() or "Chyba při dekódování base64.")

                data = r.content
                st.success(f"Dekódováno: {fmt_bytes(len(data))}")
                dl_name = _extract_filename_from_cd(
                    r.headers.get("Content-Disposition"), f"{fname}.{out}"
                )
                st.download_button(
                    "Stáhnout",
                    data=data,
                    file_name=dl_name,
                    mime=mime_map[out],
                    use_container_width=True,
                    key="conv_dl",
                )
            except Exception as e:
                st.error(str(e) or "Chyba při dekódování base64.")

    with tab_dasta:
        f = st.file_uploader("DASTA soubor (.txt / .xml)", type=["txt", "xml"], key="ext_file")
        pretty = st.checkbox("Naformátovat XML na řádky", value=True, key="ext_file_pretty")
        st.caption(
            "Formátování mění bílé znaky — slouží ke čtení a ručním úpravám, ne k dalšímu odeslání."
        )

        if st.button("Vytáhnout", type="primary", use_container_width=True, key="ext_file_btn"):
            try:
                if not f:
                    raise ValueError("Nejprve nahraj soubor.")
                r = requests.post(
                    _api_url("/api/dasta/extract"),
                    files={"file": (f.name, f.getvalue(), "application/octet-stream")},
                    data={"pretty": "1" if pretty else "0"},
                    timeout=60,
                )
                if not r.ok:
                    raise ValueError((r.text or "").strip() or "Chyba při hledání base64.")
                st.session_state["ext_file_res"] = r.json()
            except Exception as e:
                st.session_state.pop("ext_file_res", None)
                st.error(str(e) or "Chyba při hledání base64.")

        res = st.session_state.get("ext_file_res")
        if res:
            st.success(f"Nalezeno příloh: {res.get('count', 0)}")
            _render_blobs(res.get("blobs") or [], key_prefix="extf")

    with tab_text:
        txt = st.text_area(
            "Obsah DASTA nebo samotný base64",
            height=200,
            placeholder="Vlož celý soubor, jen řádek s <dsip:ktext…>, nebo holý base64…",
            key="ext_text",
        )
        pretty_t = st.checkbox("Naformátovat XML na řádky", value=True, key="ext_text_pretty")

        if st.button("Dekódovat", type="primary", use_container_width=True, key="ext_text_btn"):
            try:
                r = requests.post(
                    _api_url("/api/dasta/decode"),
                    json={"text": txt, "pretty": pretty_t},
                    timeout=60,
                )
                if not r.ok:
                    raise ValueError((r.text or "").strip() or "Chyba při dekódování.")
                st.session_state["ext_text_res"] = r.json()
            except Exception as e:
                st.session_state.pop("ext_text_res", None)
                st.error(str(e) or "Chyba při dekódování.")

        res_t = st.session_state.get("ext_text_res")
        if res_t:
            st.success(f"Nalezeno příloh: {res_t.get('count', 0)}")
            _render_blobs(res_t.get("blobs") or [], key_prefix="extt")


def page_compress() -> None:
    _section_header("Compress", "Komprese a konverze obrázků (PNG/JPG).")

    img = st.file_uploader("Nahraj obrázek", type=["png", "jpg", "jpeg"])
    if not img:
        return

    base = os.path.splitext(img.name)[0]
    st.image(img.getvalue(), caption=f"Originál ({img.name}, {fmt_bytes(img.size)})", use_container_width=True)

    mode = st.radio("Režim", ["Komprese", "Změna formátu"], horizontal=True, index=0)

    if mode == "Komprese":
        out_fmt_ui = st.radio("Výstupní formát", ["PNG", "JPG / JPEG"], horizontal=True, index=1)
        out_fmt = "PNG" if out_fmt_ui == "PNG" else "JPEG"

        scale = st.slider("Zmenšení rozlišení (%)", min_value=5, max_value=100, value=100, step=1)
        quality = 85
        if out_fmt == "JPEG":
            quality = st.slider("Kvalita JPG (%)", min_value=1, max_value=100, value=85, step=1)

        if st.button("Vygenerovat", type="primary", use_container_width=True):
            try:
                filename_base = safe_filename(base, default="image")
                files = {"file": (img.name, img.getvalue(), img.type or "application/octet-stream")}
                data = {
                    "out": out_fmt,
                    "scale_percent": str(scale),
                    "jpeg_quality": str(quality),
                    "filename_base": filename_base,
                }
                r = requests.post(_api_url("/api/image/compress"), files=files, data=data, timeout=60)
                if not r.ok:
                    raise ValueError((r.text or "").strip() or "Chyba při zpracování obrázku.")

                out_bytes = r.content
                dl_name = _extract_filename_from_cd(
                    r.headers.get("Content-Disposition"),
                    f"{filename_base}_out.jpg",
                )
                st.image(out_bytes, caption=f"Výsledek ({fmt_bytes(len(out_bytes))})", use_container_width=True)
                st.download_button(
                    "Stáhnout výsledek",
                    data=io.BytesIO(out_bytes),
                    file_name=dl_name,
                    mime=r.headers.get("Content-Type") or "application/octet-stream",
                    use_container_width=True,
                )
            except Exception as e:
                st.error(str(e) or "Chyba při zpracování obrázku.")
    else:
        out_fmt_ui = st.radio("Převést do formátu", ["PNG", "JPG / JPEG"], horizontal=True, index=0)
        out_fmt = "PNG" if out_fmt_ui == "PNG" else "JPEG"

        quality = 92
        if out_fmt == "JPEG":
            quality = st.slider("Kvalita JPG (%)", min_value=1, max_value=100, value=92, step=1)

        if st.button("Převést", type="primary", use_container_width=True):
            try:
                filename_base = safe_filename(base, default="image")
                files = {"file": (img.name, img.getvalue(), img.type or "application/octet-stream")}
                data = {
                    "out": out_fmt,
                    "jpeg_quality": str(quality),
                    "filename_base": filename_base,
                }
                r = requests.post(_api_url("/api/image/reformat"), files=files, data=data, timeout=60)
                if not r.ok:
                    raise ValueError((r.text or "").strip() or "Chyba při převodu.")

                out_bytes = r.content
                dl_name = _extract_filename_from_cd(
                    r.headers.get("Content-Disposition"),
                    f"{filename_base}.png",
                )
                st.image(out_bytes, caption=f"Výsledek ({fmt_bytes(len(out_bytes))})", use_container_width=True)
                st.download_button(
                    "Stáhnout převedený obrázek",
                    data=io.BytesIO(out_bytes),
                    file_name=dl_name,
                    mime=r.headers.get("Content-Type") or "application/octet-stream",
                    use_container_width=True,
                )
            except Exception as e:
                st.error(str(e) or "Chyba při převodu.")


def page_pfx() -> None:
    _section_header("Create", "Generování a extrakce PFX souborů (lokálně).")

    tab_make, tab_wrap, tab_extract = st.tabs(["✦ Vytvořit PFX", "⧉ Zabalit do PFX", "⊡ Rozbalit PFX"])

    with tab_make:
        st.subheader("Self-signed PFX")
        col1, col2 = st.columns(2)
        with col1:
            cn = st.text_input("Common Name (CN) *", placeholder="mujserver.cz")
            o = st.text_input("Organization (O)", placeholder="Moje Firma s.r.o.")
            ou = st.text_input("Organizational Unit (OU)", placeholder="IT")
        with col2:
            l = st.text_input("Locality (L)", placeholder="Praha")
            st_ = st.text_input("State (ST)", placeholder="Hlavní město Praha")
            c = st.text_input("Country (C)", placeholder="CZ", max_chars=2)

        col3, col4 = st.columns(2)
        with col3:
            bits = st.selectbox("Délka klíče RSA", [2048, 4096], index=0)
            days = st.number_input("Platnost (dny)", min_value=1, max_value=9999, value=365, step=1)
        with col4:
            p1 = st.text_input("Heslo PFX *", type="password")
            p2 = st.text_input("Potvrdit heslo *", type="password")

        if st.button("Vygenerovat .pfx", type="primary", use_container_width=True, key="make_pfx"):
            try:
                r = requests.post(
                    _api_url("/api/pfx/make-self-signed"),
                    json={
                        "common_name": cn,
                        "organization": o,
                        "organizational_unit": ou,
                        "locality": l,
                        "state": st_,
                        "country": c,
                        "rsa_bits": int(bits),
                        "days_valid": int(days),
                        "pfx_password": p1,
                        "pfx_password2": p2,
                    },
                    timeout=60,
                )
                if not r.ok:
                    raise ValueError((r.text or "").strip() or "Chyba při generování PFX.")

                pfx_bytes = r.content
                dl_name = _extract_filename_from_cd(r.headers.get("Content-Disposition"), "certifikat.pfx")
                st.success("Hotovo.")
                st.download_button(
                    f"Stáhnout {dl_name}",
                    data=io.BytesIO(pfx_bytes),
                    file_name=dl_name,
                    mime="application/x-pkcs12",
                    use_container_width=True,
                )
            except Exception as e:
                st.error(str(e) or "Chyba při generování PFX.")

    with tab_wrap:
        st.subheader("Cert + key (+ chain) → PFX")
        cert_file = st.file_uploader("Certifikát (PEM/DER) *", type=["pem", "crt", "cer", "der"], key="wrap_cert")
        key_file = st.file_uploader("Privátní klíč (PEM) *", type=["key", "pem"], key="wrap_key")
        chain_file = st.file_uploader("CA řetězec (PEM, volitelné)", type=["pem", "crt", "cer"], key="wrap_chain")

        col1, col2 = st.columns(2)
        with col1:
            pfx_password = st.text_input("Heslo PFX *", type="password", key="wrap_p1")
        with col2:
            pfx_password2 = st.text_input("Potvrdit heslo PFX *", type="password", key="wrap_p2")

        key_password = st.text_input("Heslo privátního klíče (pokud je šifrovaný)", type="password", key="wrap_kp")
        friendly_name = st.text_input("Friendly name (volitelné)", key="wrap_fn")

        if st.button("Zabalit do .pfx", type="primary", use_container_width=True, key="wrap_btn"):
            try:
                if not cert_file:
                    raise ValueError("Nejprve nahraj certifikát.")
                if not key_file:
                    raise ValueError("Nejprve nahraj privátní klíč.")

                files = {
                    "cert": (cert_file.name, cert_file.getvalue(), "application/octet-stream"),
                    "key": (key_file.name, key_file.getvalue(), "application/octet-stream"),
                }
                if chain_file:
                    files["chain"] = (chain_file.name, chain_file.getvalue(), "application/octet-stream")

                data = {
                    "pfxPassword": pfx_password,
                    "pfxPassword2": pfx_password2,
                    "keyPassword": (key_password or "").strip(),
                    "friendlyName": (friendly_name or "").strip(),
                }

                r = requests.post(_api_url("/api/pfx/wrap"), files=files, data=data, timeout=60)
                if not r.ok:
                    raise ValueError((r.text or "").strip() or "Chyba při balení.")

                pfx_bytes = r.content
                dl_name = _extract_filename_from_cd(r.headers.get("Content-Disposition"), "certifikat.pfx")
                st.success("Hotovo.")
                st.download_button(
                    f"Stáhnout {dl_name}",
                    data=io.BytesIO(pfx_bytes),
                    file_name=dl_name,
                    mime="application/x-pkcs12",
                    use_container_width=True,
                )
            except Exception as e:
                st.error(str(e) or "Chyba při balení.")

    with tab_extract:
        st.subheader("PFX → PEM")
        pfx_file = st.file_uploader("Nahraj .pfx / .p12", type=["pfx", "p12"], key="ext_pfx")
        pfx_pass = st.text_input("Heslo souboru (pokud má)", type="password", key="ext_pass")

        if st.button("Rozbalit", type="primary", use_container_width=True, key="ext_btn"):
            try:
                if not pfx_file:
                    raise ValueError("Nejprve nahraj .pfx soubor.")

                files = {"file": (pfx_file.name, pfx_file.getvalue(), "application/x-pkcs12")}
                data = {"pass": (pfx_pass or "")}
                r = requests.post(_api_url("/api/pfx/extract"), files=files, data=data, timeout=60)
                if not r.ok:
                    raise ValueError((r.text or "").strip() or "Chyba při rozbalování.")

                res = r.json()
                st.success("Hotovo.")

                st.text_area("Certifikát (PEM)", value=res.get("cert_pem") or "", height=200)
                st.download_button(
                    "Stáhnout certifikat.pem",
                    data=(res.get("cert_pem") or "").encode("utf-8"),
                    file_name="certifikat.pem",
                    mime="application/x-pem-file",
                    use_container_width=True,
                )

                if res.get("key_pem"):
                    st.text_area("Privátní klíč (PEM)", value=res.get("key_pem") or "", height=200)
                    st.download_button(
                        "Stáhnout privatni-klic.key",
                        data=(res.get("key_pem") or "").encode("utf-8"),
                        file_name="privatni-klic.key",
                        mime="application/x-pem-file",
                        use_container_width=True,
                    )

                if res.get("chain_pem"):
                    st.text_area("CA řetězec (PEM)", value=res.get("chain_pem") or "", height=200)
                    st.download_button(
                        "Stáhnout chain.pem",
                        data=(res.get("chain_pem") or "").encode("utf-8"),
                        file_name="chain.pem",
                        mime="application/x-pem-file",
                        use_container_width=True,
                    )
            except Exception as e:
                st.error(str(e) or "Chyba při rozbalování.")


def main() -> None:
    st.set_page_config(page_title="zZHelpers", layout="centered")

    with st.sidebar:
        try:
            st.image("LogoZz.jpg", use_container_width=True)
        except Exception:
            pass

    pages = {
        "Convert": page_convert,
        "Compress": page_compress,
        "Create": page_pfx,
    }

    choice = st.sidebar.radio("zZHelpers", list(pages.keys()))
    _health_badge()
    pages[choice]()

