"""Halaman terpisah: rumah sampai 760 jt dalam tiga kelompok wilayah, diurutkan dari yang paling cocok untuk berangkat
ke Manggala Wanabakti, dengan catatan cara bayar langsung ke developer atau pemilik.

Diminta 22 Desember 2026. Kelompok:
  1. Pondok Kelapa, Duren Sawit, Pondok Bambu (batas kelurahan dari OpenStreetMap; rumah tanpa titik dari teks lokasi)
  2. Bekasi (Kota dan Kabupaten, termasuk Jatiasih, Jatiwarna, Jatimakmur yang di shortlist disembunyikan)
  3. Sekitar TMII dan Tamini Square: wilayah fokus shortlist (kolom `fokus` dari 08b_fokus.py: Kramat Jati, Makasar,
     Lubang Buaya, Bambu Apus, Ceger, Cipayung tanpa Cilangkap ke selatan, Setu)

Urutan "paling cocok": dulu kelas syarat (1 semua syarat jelas terpenuhi, 2 ada yang belum jelas, 3 di luar
cluster/komplek, 4 gugur karena luas tanah, mobil, carport, atau banjir), lalu menit pagi ke Manggala Wanabakti.
Menit pagi = rute mobil OSRM tercepat (boleh lewat tol) x faktor macet pagi (2,4), atau angka Google Maps kalau ada.
Gerbang tol terdekat ke arah Senayan dihitung seperti ringkasan_jakarta.py.

Cara bayar hanya dibaca dari judul, isi iklan, dan catatan (bukan dari pilihan standar di formulir situs iklan), dan
potongan kalimatnya ikut ditampilkan sebagai bukti.

    ..\\.venv\\Scripts\\python kelompok_wilayah.py
Hasil: output/kelompok_wilayah.html, .md, dan .csv. Baca db/shortlist.duckdb (jalankan pipeline dulu).
Versi publik output/grouping.html dan grouping.csv (disalin publik.py ke repo shortlist-housing): tanpa rumah dari
catatan survei (id W-), dan cara bayar hanya dari judul dan isi iklan, bukan dari catatan.
"""
from __future__ import annotations

import csv
import html
import importlib
import json
import re

import duckdb
from shapely.geometry import LineString, Point
from shapely.ops import polygonize, unary_union

from umum import DB, OUT, ambil
from ringkasan_jakarta import gerbang_terdekat, ke_kantor, km_lurus

halaman = importlib.import_module("10_halaman")
hasil_mod = importlib.import_module("09_hasil")

MAKS_JT = 760
DIPERBARUI = "23 Desember 2026"   # tanggal di halaman dan md
DATA_SAMPAI = "23 Desember"       # tanggal data shortlist (rumah123 dan DM terakhir)
KOTAK_DS = "-6.27,106.87,-6.20,106.97"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
KEL_DS = {"pondokkelapa": "Pondok Kelapa", "durensawit": "Duren Sawit", "pondokbambu": "Pondok Bambu"}
TEKS_DS = re.compile(r"(?i)\b(pondok\s*kelapa|duren\s*sawit|pondok\s*bambu)\b")
# komplek atau lokasi yang menyebut Bekasi atau Bintara (Bintara Jaya di Bekasi Barat, bersebelahan dengan Pondok Kelapa)
TEKS_BEKASI = re.compile(r"(?i)\b(bekasi|bintara)\b")
TEKS_BINTARA = re.compile(r"(?i)\bbintara\b")
# permintaan 23 Des: di tiap kelompok rumah Jakarta dulu, rumah luar Jakarta di bawahnya (diberi tanda dan garis pemisah)
TEKS_JKT = re.compile(r"(?i)\b(jakarta|jaktim|jkt|dki)\b")
TEKS_LUAR = re.compile(r"(?i)\b(bekasi|depok|bogor|tangerang|tangsel|cileungsi|gunung\s*putri|cimanggis|bintara)\b")

KELOMPOK = [
    ("ds", "Pondok Kelapa, Duren Sawit, Pondok Bambu",
     "Batas tiga kelurahan dari OpenStreetMap. Pondok Kopi, Malaka, dan Klender (masih Kecamatan Duren Sawit) tidak ikut. "
     "Rumah di Bintara (Kota Bekasi, bersebelahan dengan Pondok Kelapa) ikut di sini di bagian luar Jakarta, setelah "
     "semua rumah Jakarta. Rumah Bintara juga tetap ada di kelompok Bekasi."),
    ("bks", "Bekasi",
     "Kota dan Kabupaten Bekasi, termasuk Pondok Gede dan Jatiwaringin. Jatiasih, Jatiwarna, dan Jatimakmur ikut di sini "
     "walaupun di shortlist disembunyikan (tidak ada bis jemputan ke gerbang tol di sana)."),
    ("tmii", "TMII, Tamini Square, Bambu Apus, Cipayung, Kramat Jati, Lubang Buaya",
     "Sama dengan wilayah fokus shortlist: Kramat Jati, Makasar, Lubang Buaya, Bambu Apus, Ceger, Cipayung (tidak sampai "
     "Cilangkap ke selatan), dan Setu. Nomor shortlist ditulis kalau rumahnya bernomor."),
    ("cbb", "Cibubur, Kranggan, dan sekitarnya",
     "Titik rumah paling jauh 3,5 km garis lurus dari Cibubur Junction atau Kranggan (Jatisampurna). Rumah yang titiknya "
     "masih perkiraan atau tidak ada ikut kalau lokasi iklannya menyebut Cibubur, Kranggan, Jatisampurna, Jatikarya, "
     "Jatiranggon, Jatiraden, Harjamukti, Pondok Ranggon, Kota Wisata, Legenda Wisata, atau Citra Grand. Ini lintas Jakarta "
     "Timur, Kota Bekasi, Depok, dan Kabupaten Bogor: rumah Jakarta Timur (Cibubur, Ciracas, Pondok Ranggon) di atas, "
     "rumah Kranggan, Jatisampurna, Harjamukti, dan Kota Wisata di bagian luar Jakarta. Rumah Kranggan dan Jatisampurna "
     "juga muncul di kelompok Bekasi."),
]
# pusat kelompok Cibubur (Nominatim, 22 Des 2026) dan radius garis lurus
PUSAT_CBB = [(-6.36877, 106.89363), (-6.37004, 106.91948)]   # Cibubur Junction, Kranggan (Jatisampurna)
KM_CBB = 3.5
TEKS_CBB = re.compile(r"(?i)\b(cibubur|kranggan|jati\s*sampurna|jati\s*karya|jati\s*ranggon|jati\s*raden|harjamukti|"
                      r"pondok\s*rang+o+n|kota\s*wisata|legenda\s*wisata|citra\s*grand)\b")

# cara bayar, urut dari yang paling membantu tanpa bank. Pola dicari di judul + isi iklan + catatan (huruf kecil).
CARA_BAYAR = [
    ("cicil langsung ke developer", "dev",
     r"cicil\w*\s*(langsung\s*)?(ke\s*)?(developer|dev\b|pengembang)|in[- ]?house|kredit\s*(langsung\s*)?(ke\s*)?developer|"
     r"angsur\w*\s*(langsung\s*)?(ke\s*)?developer|kpr\s*(syariah\s*)?(developer|langsung|in[- ]?house)|"
     r"kredit\s*syariah\s*developer"),
    ("cicil langsung ke pemilik", "pem",
     r"cicil\w*\s*(pribadi|ke\s*(pemilik|owner|penjual)|langsung\s*ke\s*(pemilik|owner|penjual))|"
     r"angsur\w*\s*(langsung\s*)?ke\s*(pemilik|owner|penjual)|kpr\s*pribadi"),
    ("syariah tanpa bank", "tb",
     r"tanpa\s*bank|non[- ]?bank|tanpa\s*(bi\s*che?c?king|cek\s*bi|slik)|tanpa\s*riba|bebas\s*riba|anti\s*riba|"
     r"syariah\s*tanpa\s*bank|tanpa\s*sita"),
    ("cicilan flat / tanpa bunga", "flat",
     r"cicilan?\s*flat|angsuran\s*flat|tanpa\s*bunga|0\s*%\s*bunga|bunga\s*0\s*%"),
    ("cash bertahap / tempo", "ct",
     r"cash\s*(bertahap|tempo|termin|berjangka|tahap)|tunai\s*bertahap|bayar\s*bertahap|bertahap\s*\d+\s*(x|kali|bulan)|"
     r"(cash|keras)\s*(/|&|,|atau|dan)\s*(cash\s*)?(bertahap|tempo)"),
    ("cash keras", "ck", r"cash\s*[ck]eras|tunai\s*keras|hard\s*cash"),
]
CARA_RE = [(n, k, re.compile(p)) for n, k, p in CARA_BAYAR]
# "cicil langsung" tanpa menyebut siapa: ke developer kalau rumah baru, selain itu ke pemilik
CICIL_LANGSUNG = re.compile(r"cicil\w*\s*langsung\b")
# "cicilan flat" pada rumah subsidi atau KPR bank adalah cicilan bank berbunga tetap, bukan cicilan ke penjual
KPR_BANK = re.compile(r"subsidi|flpp|\bbtn\b|kpr\s*bank|bank\s*(bri|bni|mandiri|bsi)")
HP = re.compile(r"(?:\+?62|\b0)\s?8[\d\s.\-]{7,14}\d")


def tanpa_hp(t: str) -> str:
    return HP.sub("[nomor]", t or "")


def bersih(t: str) -> str:
    t = html.unescape(html.unescape(t or "")).replace("\u2013", "-").replace("\u2014", "-")
    return re.sub(r"\s+", " ", t).strip()


def cara_bayar(teks: str, rumah_baru: bool) -> tuple[list[str], str]:
    """(daftar kunci cara bayar, potongan kalimat bukti untuk yang pertama ketemu). Pola dicari di huruf kecil,
    potongan diambil dari teks asli, nomor HP disamarkan."""
    teks = bersih(teks)
    kecil = teks.lower() if len(teks.lower()) == len(teks) else teks
    cocok = [(k, pola.search(kecil)) for _, k, pola in CARA_RE]
    cocok = [(k, m) for k, m in cocok if m and not (k == "flat" and KPR_BANK.search(kecil))]
    if not any(k in ("dev", "pem") for k, _ in cocok) and (m := CICIL_LANGSUNG.search(kecil)):
        cocok.insert(0, ("dev" if rumah_baru else "pem", m))
    urut = [k for _, k, _ in CARA_BAYAR]
    cocok.sort(key=lambda x: urut.index(x[0]))
    bukti = ""
    if cocok:
        m = cocok[0][1]
        a, b = max(0, m.start() - 60), min(len(teks), m.end() + 80)
        bukti = ("..." if a else "") + tanpa_hp(teks[a:b]).strip() + ("..." if b < len(teks) else "")
    return [k for k, _ in cocok], bukti


def batas_ds() -> dict:
    nama = "Pondok Kelapa|Duren Sawit|Pondok Bambu"
    q = (f'[out:json][timeout:120];relation["boundary"="administrative"]["admin_level"="7"]'
         f'["name"~"^({nama})$"]({KOTAK_DS});out geom;')
    data = None
    for url in OVERPASS:
        data = ambil(url, kelompok="overpass", post=q, jeda=5, timeout=200)
        if data and data.get("elements"):
            break
    poli = {}
    for el in (data or {}).get("elements", []):
        kunci = re.sub(r"[^a-z]", "", el.get("tags", {}).get("name", "").lower())
        if kunci not in KEL_DS:
            continue
        garis = [LineString([(p["lon"], p["lat"]) for p in m["geometry"]]) for m in el.get("members", [])
                 if m.get("type") == "way" and m.get("role") in ("outer", "") and len(m.get("geometry") or []) >= 2]
        g = unary_union(list(polygonize(unary_union(garis))))
        if not g.is_empty:
            poli[KEL_DS[kunci]] = g.union(poli[KEL_DS[kunci]]) if KEL_DS[kunci] in poli else g
    kurang = set(KEL_DS.values()) - set(poli)
    if kurang:
        raise SystemExit(f"Overpass tidak mengembalikan batas: {', '.join(sorted(kurang))}. Coba lagi nanti.")
    return poli


def di_jakarta(r: dict) -> bool:
    """Rumah di DKI Jakarta? Lokasi iklan yang jelas menyebut kota luar Jakarta menang, lalu titik pasti, lalu teks
    wilayah iklan, lalu titik perkiraan, lalu teks judul. Yang tetap tidak jelas dihitung luar Jakarta (bagian bawah).
    Titik "pasti" bisa meleset ke seberang batas (komplek dicari dari nama, RT DKI dihitung sampai 60 m), karena itu
    teks lokasi didahulukan."""
    lok = f"{r['lokasi'] or ''} {r['komplek'] or ''}"
    if TEKS_LUAR.search(lok) and not TEKS_JKT.search(lok):
        return False
    if r["ketepatan"] in ("tepat", "komplek") and r["di_dki"] is not None:
        return bool(r["di_dki"])
    w = r["wilayah"] or ""
    if "jakarta" in w.lower():
        return True
    if TEKS_LUAR.search(w):
        return False
    if r["di_dki"] is not None:
        return bool(r["di_dki"])
    t = f"{r['lokasi'] or ''} {r['komplek'] or ''} {r['judul'] or ''}"
    return bool(TEKS_JKT.search(t)) and not TEKS_LUAR.search(t)


def kelas(r: dict) -> tuple[int, str]:
    gugur = [n for k, n in (("k_lt", "luas tanah di bawah 36 m²"), ("k_mobil", "mobil tidak sampai depan rumah"),
                             ("k_carport", "tidak bisa ada carport"), ("k_banjir", "ada catatan banjir"))
             if r[k] == "tidak"]
    if gugur:
        return 4, "; ".join(gugur)
    if r["k_komplek"] == "tidak":
        return 3, "tidak menyebut cluster atau komplek"
    belum = [n for k, n in (("k_lt", "luas tanah"), ("k_mobil", "akses mobil"), ("k_carport", "carport"),
                            ("k_banjir", "banjir")) if r[k] in ("belum jelas", "tidak dihitung")]
    if r["ketepatan"] not in ("tepat", "komplek"):
        belum.append("titik lokasi")
    return (2, "belum jelas: " + ", ".join(belum)) if belum else (1, "semua syarat terpenuhi")


def main() -> None:
    c = duckdb.connect(str(DB), read_only=True)
    faktor = float(c.execute("select nilai from parameter where nama = 'faktor_macet_pagi'").fetchall()[0][0])
    nomor = hasil_mod.hitung_nomor(c)
    gerbang = c.execute("select id_gerbang, nama, lat, lon, ruas_pertama, mnt_ke_kantor_lancar, km_ke_kantor "
                        "from gerbang").fetchall()
    kol = ["id_rumah", "sumber", "judul", "rp", "lt", "lb", "kt", "lantai", "surat", "lokasi", "komplek", "wilayah",
           "ketepatan", "lat", "lon", "k_lt", "k_komplek", "k_mobil", "k_carport", "k_banjir", "banjir_dasar",
           "gerbang", "mnt_gerbang_lancar", "km_gerbang", "mnt_gerbang_google", "mnt_kantor_google", "rumah_baru",
           "fokus", "dikecualikan", "area_kecuali", "mnt_tamini_pagi", "link", "teks", "catatan", "tanggal", "status", "kelompok_wilayah", "di_dki"]
    rows = [dict(zip(kol, r)) for r in c.execute(f"""
        select {', '.join(kol)} from kandidat
        where duplikat_dari is null and dicoret is null and coalesce(r123_status, '') <> 'hilang'
          and k_harga = 'ya' and rp <= {MAKS_JT} * 1e6""").fetchall()]
    foto = {}
    with open(OUT / "kandidat.csv", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r.get("foto"):
                foto[r["id_rumah"]] = [u for u in r["foto"].split(" | ") if u]

    poli = batas_ds()
    for r in rows:
        teks_lok = f"{r['lokasi'] or ''} {r['komplek'] or ''} {r['judul'] or ''}"
        if r["fokus"] and not r["dikecualikan"]:
            r["grup"] = "tmii"
        elif ("Bekasi" in (r["wilayah"] or "") or (r["kelompok_wilayah"] or "").startswith(("Pondok Gede", "Bekasi"))
              or TEKS_BEKASI.search(f"{r['lokasi'] or ''} {r['komplek'] or ''}")):
            r["grup"] = "bks"
        elif r["lat"] is not None and any(g.contains(Point(r["lon"], r["lat"])) for g in poli.values()):
            r["grup"] = "ds"
        elif r["lat"] is None and TEKS_DS.search(teks_lok):
            r["grup"] = "ds"
        else:
            r["grup"] = None
        if r["grup"] == "ds":
            r["kel"] = next((n for n, g in poli.items() if r["lat"] is not None and g.contains(Point(r["lon"], r["lat"]))),
                            (TEKS_DS.search(teks_lok)[1].title() if TEKS_DS.search(teks_lok) else ""))
    # permintaan 22 Des: kelompok Cibubur dan Kranggan, lintas wilayah, boleh tumpang tindih dengan kelompok lain
    cbb = []
    for r in rows:
        dekat = r["lat"] is not None and min(km_lurus((r["lat"], r["lon"]), c) for c in PUSAT_CBB) <= KM_CBB
        kira = r["lat"] is None or r["ketepatan"] not in ("tepat", "komplek")
        if dekat or (kira and TEKS_CBB.search(f"{r['lokasi'] or ''} {r['komplek'] or ''}")):
            m = TEKS_CBB.search(f"{r['lokasi'] or ''} {r['komplek'] or ''}")
            cbb.append(dict(r, grup="cbb", kel=m[1].title() if m else ""))
    rows = [r for r in rows if r["grup"]] + cbb
    # permintaan 22 Des: Bintara boleh masuk kelompok Pondok Kelapa, tetapi di bawah semua rumah Jakarta
    for r in list(rows):
        if r["grup"] == "bks" and TEKS_BINTARA.search(f"{r['lokasi'] or ''} {r['komplek'] or ''} {r['judul'] or ''}"):
            rows.append(dict(r, grup="ds", kel="Bintara, Kota Bekasi", bt=True))

    titik = sorted({(r["lat"], r["lon"]) for r in rows if r["lat"] is not None})
    kurang = sorted({(r["lat"], r["lon"]) for r in rows if r["lat"] is not None and r["gerbang"] is None})
    print(f"{len(rows)} rumah; {len(titik)} titik ke Manggala, {len(kurang)} titik dihitung gerbangnya")
    langsung = ke_kantor(titik)
    gb = gerbang_terdekat(kurang, gerbang)

    data = []
    for r in rows:
        p = (r["lat"], r["lon"]) if r["lat"] is not None else None
        if r["gerbang"] is not None:
            g_nama, g_mnt, g_km = r["gerbang"], r["mnt_gerbang_google"] or (r["mnt_gerbang_lancar"] or 0) * faktor, r["km_gerbang"]
        elif p in gb:
            g_nama, _, d, m, _, _ = gb[p]
            g_mnt, g_km = d / 60 * faktor, m / 1000
        else:
            g_nama = g_mnt = g_km = None
        lg = langsung.get(p)
        if r["mnt_kantor_google"]:
            m_mnt, m_sumber = float(r["mnt_kantor_google"]), "Google"
        elif lg:
            m_mnt, m_sumber = lg[0] / 60 * faktor, "model"
        else:
            m_mnt, m_sumber = None, ""
        k, alasan = kelas(r)
        isi = f"{r['judul'] or ''}\n{r['teks'] or ''}\n{r['catatan'] or ''}"
        cb, bukti = cara_bayar(isi, bool(r["rumah_baru"]))
        cbp, bkp = cara_bayar(f"{r['judul'] or ''}\n{r['teks'] or ''}", bool(r["rumah_baru"]))
        lokasi = bersih(r["komplek"] if r["komplek"] and r["komplek"].lower() not in ("komplek", "cluster", "perumahan")
                        else "") or bersih(r["lokasi"]) or bersih(r["judul"])[:60]
        data.append({
            "id": r["id_rumah"], "g": r["grup"], "k": k, "al": alasan,
            "rp": round(r["rp"] / 1e6), "lt": int(r["lt"]) if r["lt"] else None,
            "lb": int(r["lb"]) if r["lb"] and r["lb"] < 1000 else None, "kt": r["kt"], "lan": r["lantai"],
            "srt": r["surat"] or "", "jd": tanpa_hp(bersih(r["judul"]))[:110], "lok": tanpa_hp(lokasi)[:90],
            "kel": r.get("kel", ""), "kom": r["k_komplek"], "sb": r["sumber"],
            "ln": (r["link"] or "").split(" | ")[0], "ft": foto.get(r["id_rumah"], [])[:3],
            "est": r["ketepatan"] != "tepat" and r["ketepatan"] != "komplek",
            "mm": round(m_mnt) if m_mnt is not None else None, "mms": m_sumber,
            "km": round(lg[1] / 1000, 1) if lg else None,
            "gt": g_nama, "gm": round(g_mnt) if g_mnt is not None else None,
            "gk": round(g_km, 1) if g_km is not None else None,
            "tm": round(r["mnt_tamini_pagi"]) if r["mnt_tamini_pagi"] is not None and r["grup"] == "tmii" else None,
            "no": nomor.get(r["id_rumah"]), "cb": cb, "bk": bukti, "baru": bool(r["rumah_baru"]),
            "kec": r["area_kecuali"] or "" if r["dikecualikan"] else "", "bj": r["k_banjir"],
            "tgl": str(r["tanggal"] or "")[:10], "bt": bool(r.get("bt")),
            # kelompok Bekasi seluruhnya luar Jakarta; di Pondok Kelapa semua kecuali salinan Bintara sudah Jakarta
            "lj": r["grup"] == "bks" or bool(r.get("bt")) or (r["grup"] != "ds" and not di_jakarta(r)),
            "cbp": cbp, "bkp": bkp,
        })
    # versi publik: tanpa catatan survei (W-), cara bayar hanya dari iklan; urutan dihitung ulang
    pub = [{**{k: v for k, v in d.items() if k not in ("cbp", "bkp")}, "cb": d["cbp"], "bk": d["bkp"]}
           for d in data if not d["id"].startswith("W-")]
    for d in data:
        del d["cbp"], d["bkp"]
    urutkan(data)
    urutkan(pub)

    tulis_csv(data, "kelompok_wilayah.csv")
    tulis_html(data, faktor, "kelompok_wilayah")
    tulis_md(data, faktor)
    tulis_csv(pub, "grouping.csv")
    tulis_html(pub, faktor, "grouping", publik=True)
    for g, nama, _ in KELOMPOK:
        dd = [d for d in data if d["g"] == g]
        print(f"  {nama}: {len(dd)} rumah, kelas {[sum(1 for d in dd if d['k'] == k) for k in (1, 2, 3, 4)]}, "
              f"cara bayar {sum(1 for d in dd if d['cb'])}")
    print("->", OUT / "kelompok_wilayah.html", "dan versi publik", OUT / "grouping.html", f"({len(pub)} baris)")


def urutkan(data: list[dict]) -> None:
    data.sort(key=lambda d: (d["lj"], d["k"], d["mm"] is None, d["mm"] or 0, d["rp"]))
    for g, *_ in KELOMPOK:
        for i, d in enumerate([d for d in data if d["g"] == g], 1):
            d["r"] = i


def tulis_csv(data: list[dict], nama: str) -> None:
    with open(OUT / nama, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["kelompok", "urut", "kelas", "keterangan_kelas", "harga_jt", "lt", "lb", "lokasi", "kelurahan",
                    "menit_ke_manggala_pagi", "sumber_menit", "km_ke_manggala", "gerbang_tol", "menit_ke_gerbang_pagi",
                    "menit_ke_tamini_square_pagi", "nomor_shortlist", "cara_bayar", "bukti_cara_bayar", "titik_perkiraan",
                    "sumber", "link", "id_rumah", "di_jakarta"])
        nama_cb = {k: n for n, k, _ in CARA_BAYAR}
        for d in data:
            w.writerow([d["g"], d["r"], d["k"], d["al"], d["rp"], d["lt"], d["lb"], d["lok"], d["kel"], d["mm"],
                        d["mms"], d["km"], d["gt"], d["gm"], d["tm"], d["no"], ", ".join(nama_cb[k] for k in d["cb"]),
                        d["bk"], "ya" if d["est"] else "", d["sb"], d["ln"], d["id"], "tidak" if d["lj"] else "ya"])


CSS_TAMBAH = """
main{max-width:1180px}
.ring{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:14px;color:var(--mut);margin:4px 0 10px}
.ring b{color:var(--fg)}
.kartu{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:12px;margin:12px 0 6px}
.kt{border:1px solid var(--line);border-radius:8px;padding:8px 10px;font-size:14px;line-height:1.45;background:var(--bg)}
.kt .fs{margin:0 0 6px}.kt .fs img{max-width:none;flex:1 1 30%}
.kt .h{font-size:17px;font-weight:700}.kt .urut{float:right;font-size:12px;color:var(--mut)}
.bd{display:inline-block;font-size:11.5px;border-radius:4px;padding:0 6px;margin:1px 3px 1px 0;white-space:nowrap}
.dev,.pem{background:#1a7f37;color:#fff}.tb,.flat{background:#0969da;color:#fff}.ct{background:#9a6700;color:#fff}
.ck{background:var(--soft);color:var(--fg);border:1px solid var(--line)}
.k1{color:#1a7f37;font-weight:600}.k2{color:#bc4c00}.k3{color:#8250df}.k4{color:#cf222e}
.bukti{display:block;color:var(--mut);font-size:12.5px;font-style:italic}
.sar{display:flex;flex-wrap:wrap;align-items:center;gap:4px 14px;font-size:14px;margin:10px 0 4px}
.sar label{white-space:nowrap}.sar input[type=search]{margin:0;min-width:220px}
td{font-size:13.5px}td.n{text-align:right;white-space:nowrap}th.s:after{content:" \\2195";color:var(--mut)}
.lj{background:#fff1e5;color:#953800;border:1px solid #f5c08a}
tr.pisah td{background:var(--soft);font-weight:700;font-size:14px;border-top:3px solid #953800}
.lagi{font-size:14px;margin:4px 0 0}.no{display:inline-block;font-size:11px;background:#7c3aed;color:#fff;border-radius:4px;padding:0 5px}
"""

SKRIP = r"""<script>
const D=JSON.parse(document.getElementById('data').textContent);
const CB={dev:'cicil langsung ke developer',pem:'cicil langsung ke pemilik',tb:'syariah tanpa bank',flat:'cicilan flat / tanpa bunga',ct:'cash bertahap / tempo',ck:'cash keras'};
const KL={1:'syarat terpenuhi',2:'perlu dicek',3:'di luar komplek',4:'gugur'};
const e=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const bd=d=>d.cb.map(k=>'<span class="bd '+k+'">'+CB[k]+'</span>').join('');
const est=d=>d.est?'~':'';
const ljb=d=>d.lj&&d.g!=='bks'?' <span class="bd lj">luar Jakarta</span>':'';
function mng(d){return d.mm==null?'<small>tanpa titik</small>':est(d)+d.mm+' mnt'+(d.km!=null?' <small>('+est(d)+d.km+' km'+(d.mms==='Google'?', Google':'')+')</small>':'')}
function gtol(d){return d.gt?e(d.gt)+' <small>'+est(d)+(d.gm!=null?d.gm+' mnt':'')+(d.gk!=null?', '+d.gk+' km':'')+'</small>':'<small>belum dihitung</small>'}
function luas(d){return (d.lt||'?')+' / '+(d.lb||'?')}
function iklan(d){return d.ln?'<a href="'+e(d.ln)+'" target="_blank" rel="noopener">'+e(d.sb)+'</a>':'<small>'+e(d.sb)+', tanpa link</small>'}
function foto(d,kelas){if(!d.ft.length)return'';const s=e(d.ft.join(' | '));return d.ft.map(u=>'<img'+(kelas?' class="'+kelas+'"':'')+' src="'+e(u)+'" data-ft="'+s+'" alt="" loading="lazy" onerror="this.remove()">').join('')}
function kartu(d){
  return '<div class="kt"><span class="urut">#'+d.r+'</span><div class="fs">'+foto(d)+'</div>'+
    '<div class="h">'+d.rp+' jt'+(d.no?' <span class="no">No '+d.no+' shortlist</span>':'')+'</div>'+
    '<div>'+e(d.lok)+(d.kel?' <small>('+e(d.kel)+')</small>':'')+ljb(d)+'</div>'+
    '<div>LT / LB '+luas(d)+(d.kt?', '+e(d.kt)+' kamar':'')+(d.baru?', rumah baru':'')+'</div>'+
    '<div>Ke Manggala pagi: <b>'+mng(d)+'</b></div>'+
    '<div>Gerbang tol: '+gtol(d)+'</div>'+
    (d.tm!=null?'<div>Ke Tamini Square: '+est(d)+d.tm+' mnt</div>':'')+
    '<div class="k'+d.k+'">'+e(d.al)+'</div>'+
    (d.kec?'<div><small>'+e(d.kec)+': tanpa bis jemputan</small></div>':'')+
    (d.cb.length?'<div>'+bd(d)+'<span class="bukti">'+e(d.bk)+'</span></div>':'')+
    '<div>'+iklan(d)+'</div></div>';
}
const KOL=[['r','#',1],['ft','Foto',0],['rp','Harga',1],['lt','LT / LB',1],['lok','Lokasi',0],['mm','Ke Manggala pagi',1],['gm','Gerbang tol',1],['tm','Tamini Sq.',1],['k','Kelas',1],['cb','Cara bayar',0],['sb','Iklan',0]];
function baris(d,g){
  return '<tr><td class="n">'+d.r+(d.no?'<br><span class="no">No '+d.no+'</span>':'')+'</td><td>'+foto(d,'tk')+'</td><td class="n">'+d.rp+' jt</td><td class="n">'+luas(d)+'</td>'+
    '<td>'+e(d.lok)+(d.kel?' <small>('+e(d.kel)+')</small>':'')+ljb(d)+(d.jd?'<br><small>'+e(d.jd)+'</small>':'')+'</td>'+
    '<td class="n">'+mng(d)+'</td><td>'+gtol(d)+'</td>'+(g==='tmii'?'<td class="n">'+(d.tm!=null?est(d)+d.tm+' mnt':'')+'</td>':'')+
    '<td><span class="k'+d.k+'">'+KL[d.k]+'</span><br><small>'+e(d.al)+(d.kec?'; '+e(d.kec)+', tanpa bis jemputan':'')+'</small></td>'+
    '<td>'+bd(d)+(d.bk?'<span class="bukti">'+e(d.bk)+'</span>':'')+'</td><td>'+iklan(d)+'</td></tr>';
}
const ST={};
function gambar(g){
  const s=ST[g],box=document.getElementById('t-'+g);
  const q=s.q.toLowerCase();
  let dd=D.filter(d=>d.g===g&&(s.gugur||d.k<4)&&(!s.kom||d.k<3)&&(!s.cb||d.cb.length)&&(!q||(d.lok+' '+d.jd+' '+d.kel+' '+d.al).toLowerCase().includes(q)));
  const k=s.urut,a=s.arah;
  dd.sort((x,y)=>{if(x.lj!==y.lj)return x.lj?1:-1;let u=x[k],v=y[k];if(k==='cb'){u=x.cb.length;v=y.cb.length}if(u==null&&v==null)return x.r-y.r;if(u==null)return 1;if(v==null)return -1;return (u<v?-1:u>v?1:x.r-y.r)*a});
  const kol=KOL.filter(c=>g==='tmii'||c[0]!=='tm');
  const n=s.n;
  box.innerHTML='<div class="tw"><table><thead><tr>'+kol.map(c=>'<th'+(c[2]?' class="s" data-k="'+c[0]+'"':'')+'>'+c[1]+'</th>').join('')+'</tr></thead><tbody>'+
    dd.slice(0,n).map((d,i)=>(d.lj&&i>0&&!dd[i-1].lj?'<tr class="pisah"><td colspan="'+kol.length+'">Di luar Jakarta ('+dd.filter(x=>x.lj).length+' rumah), selalu di bawah rumah Jakarta</td></tr>':'')+baris(d,g)).join('')+'</tbody></table></div>'+
    '<p class="lagi">'+Math.min(n,dd.length)+' dari '+dd.length+' rumah ditampilkan'+(dd.length>n?' <button data-lagi="'+g+'">tampilkan 100 lagi</button> <button data-semua="'+g+'">tampilkan semua</button>':'')+'</p>';
}
document.querySelectorAll('.sar').forEach(f=>{
  const g=f.dataset.g;ST[g]={gugur:false,kom:false,cb:false,q:'',urut:'r',arah:1,n:100};
  f.addEventListener('input',ev=>{const t=ev.target;if(t.type==='checkbox')ST[g][t.name]=t.checked;else ST[g].q=t.value;ST[g].n=100;gambar(g)});
  gambar(g);
});
document.addEventListener('click',ev=>{
  const th=ev.target.closest('th.s');
  if(th){const g=th.closest('[id^=t-]').id.slice(2),s=ST[g],k=th.dataset.k;s.arah=s.urut===k?-s.arah:1;s.urut=k;gambar(g);return}
  const b=ev.target.closest('[data-lagi],[data-semua]');
  if(b){const g=b.dataset.lagi||b.dataset.semua;ST[g].n=b.dataset.semua?1e9:ST[g].n+100;gambar(g)}
});
document.querySelectorAll('.kartu').forEach(k=>{const g=k.dataset.g;k.innerHTML=D.filter(d=>d.g===g&&d.k<4).slice(0,12).map(kartu).join('')});
</script>"""


def tulis_html(data: list[dict], faktor: float, berkas: str, publik: bool = False) -> None:
    ribu = lambda n: f"{n:,}".replace(",", ".")
    isi = ['<h1>Rumah sampai 760 jt per wilayah, urut dari yang paling cocok ke Manggala</h1>',
           f'<p>Diperbarui {DIPERBARUI} dari data shortlist {DATA_SAMPAI} (rumah123, Pinhome, Facebook Marketplace, '
           + ('dan post Threads). Iklan ganda, rumah yang sudah kami coret, ' if publik else
              'post Threads, dan catatan survei kami). Iklan ganda, rumah yang kalian coret, ')
           + 'iklan rumah123 yang sudah hilang, '
           f'dan iklan tanpa harga atau over kredit tidak ikut.</p>',
           '<p>Cara mengurutkan: pertama kelas syarat, lalu waktu pagi ke Manggala Wanabakti. Kelas 1 berarti luas tanah '
           'minimal 36 m², mobil sampai depan rumah, ada carport, di dalam cluster atau komplek, tidak ada catatan banjir, '
           'dan titiknya tepat. Kelas 2 sama, tetapi ada yang belum jelas (paling sering titik lokasi dan banjir). Kelas 3 '
           'lolos semuanya kecuali tidak menyebut cluster atau komplek. Kelas 4 gugur karena luas tanah, mobil, carport, '
           'atau banjir, dan disembunyikan kecuali dicentang. Klik judul kolom untuk mengurutkan menurut kolom itu saja.</p>',
           '<p>Di tiap kelompok rumah Jakarta selalu di atas. Rumah di luar Jakarta (Bekasi, Depok, Bogor, atau yang '
           'wilayahnya belum jelas) diberi tanda <span class="bd lj">luar Jakarta</span> dan ditaruh di bawah garis '
           'pemisah, juga waktu tabel diurutkan menurut kolom lain. Jakarta atau bukan dibaca dari titik yang tepat, '
           'lalu dari wilayah di iklan.</p>',
           f'<p>Waktu ke Manggala = rute mobil tercepat OSRM (boleh lewat tol) dikali {kom(faktor)} untuk jam berangkat '
           'pukul 06.30, atau angka Google Maps kalau sudah pernah dicek. Angka bertanda ~ memakai titik perkiraan, jadi '
           'bisa meleset beberapa kilometer. Gerbang tol adalah gerbang terdekat yang rutenya menerus ke arah Senayan.</p>',
           '<p>Cara bayar hanya dibaca dari judul' + (' dan isi iklan' if publik else ', isi iklan, dan catatan')
           + ', bukan dari pilihan standar di formulir situs '
           'iklan. Potongan kalimatnya ditulis miring di bawah label, jadi bisa dicek sendiri: '
           '<span class="bd dev">cicil langsung ke developer</span><span class="bd pem">cicil langsung ke pemilik</span>'
           '<span class="bd tb">syariah tanpa bank</span><span class="bd flat">cicilan flat / tanpa bunga</span>'
           '<span class="bd ct">cash bertahap / tempo</span><span class="bd ck">cash keras</span>. '
           '"Cash bertahap" dan "cash keras" sering hanya daftar pilihan di iklan developer, jadi tanyakan berapa kali '
           'bayar, jarak antar pembayaran, dan apakah harganya sama dengan harga cash keras.</p>',
           '<p>Lompat ke: ' + " · ".join(f'<a href="#{g}">{html.escape(n)}</a>' for g, n, _ in KELOMPOK) + '</p>']
    for g, nama, ket in KELOMPOK:
        dd = [d for d in data if d["g"] == g]
        n = [sum(1 for d in dd if d["k"] == k) for k in (1, 2, 3, 4)]
        ncb = sum(1 for d in dd if d["cb"] and d["k"] < 4)
        ndev = sum(1 for d in dd if set(d["cb"]) & {"dev", "pem", "tb", "flat"} and d["k"] < 4)
        mm = sorted(d["mm"] for d in dd if d["mm"] is not None and d["k"] < 4)
        nlj = sum(1 for d in dd if d["lj"])
        isi += [f'<h2 id="{g}">{html.escape(nama)}</h2>', f'<p>{html.escape(ket)}</p>',
                f'<div class="ring"><span><b>{ribu(len(dd))}</b> rumah sampai 760 jt'
                + (f' ({ribu(len(dd) - nlj)} di Jakarta, ditaruh di atas)' if g == "bks" and nlj < len(dd) else
                   f' ({ribu(nlj)} di luar Jakarta, ditaruh di bawah)' if g != "bks" and nlj else '') + '</span>'
                f'<span class="k1">{n[0]} syarat terpenuhi</span><span class="k2">{ribu(n[1])} perlu dicek</span>'
                f'<span class="k3">{ribu(n[2])} di luar komplek</span><span class="k4">{ribu(n[3])} gugur</span>'
                f'<span>{ncb} rumah (tanpa yang gugur) menyebut cara bayar ke penjual atau developer, {ndev} di antaranya cicilan langsung '
                f'atau tanpa bank</span>'
                + (f'<span>ke Manggala pagi: tercepat {mm[0]} mnt, tengah-tengah {mm[len(mm) // 2]} mnt</span>' if mm else "")
                + '</div>',
                '<h3>Paling cocok (12 teratas, tanpa yang gugur)</h3>', f'<div class="kartu" data-g="{g}"></div>',
                '<h3>Semua rumah</h3>',
                f'<div class="sar" data-g="{g}"><input type="search" placeholder="cari lokasi, komplek, judul">'
                '<label><input type="checkbox" name="kom"> hanya cluster/komplek</label>'
                '<label><input type="checkbox" name="cb"> hanya yang menyebut cara bayar</label>'
                '<label><input type="checkbox" name="gugur"> tampilkan yang gugur</label></div>',
                f'<div id="t-{g}"></div>']
    data_js = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    teks = ('<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width,initial-scale=1"><title>Rumah per wilayah ke Manggala</title>'
            f'<style>{halaman.CSS}{CSS_TAMBAH}</style></head><body>'
            '<nav><b class="judul">Shortlist rumah</b><a class="tab" href="index.html">Ringkasan</a>'
            '<a class="tab" href="peta_shortlist.html">Peta shortlist</a><a class="tab" href="kandidat.html">Tabel kandidat</a>'
            f'<a class="tab aktif" href="{berkas}.html">Per wilayah ke Manggala</a>'
            f'<a class="tab" href="{berkas}.csv">CSV</a></nav>'
            f'<main>{"".join(isi)}</main><script type="application/json" id="data">{data_js}</script>'
            f'{halaman.LIHAT_FOTO}{SKRIP}</body></html>')
    (OUT / f"{berkas}.html").write_text(teks, encoding="utf-8")


def tulis_md(data: list[dict], faktor: float) -> None:
    """Ringkasan markdown: per kelompok 15 rumah teratas (tanpa yang gugur) dan semua yang menyebut cara bayar."""
    nama_cb = {k: n for n, k, _ in CARA_BAYAR}
    sel = lambda v: "" if v is None else str(v).replace("|", "/")
    est = lambda d: "~" if d["est"] else ""
    iklan = lambda d: f"[{d['sb']}]({d['ln']})" if d["ln"] else f"{d['sb']}, tanpa link"
    mng = lambda d: f"{est(d)}{d['mm']} mnt" + (" (Google)" if d["mms"] == "Google" else "") if d["mm"] is not None else "tanpa titik"
    gt = lambda d: f"{d['gt']}, {est(d)}{d['gm']} mnt" if d["gt"] and d["gm"] is not None else "belum dihitung"
    kl = {1: "syarat terpenuhi", 2: "perlu dicek", 3: "di luar komplek", 4: "gugur"}
    L = ["# Rumah sampai 760 jt per wilayah, urut dari yang paling cocok ke Manggala", "",
         f"Diperbarui {DIPERBARUI} dari data shortlist {DATA_SAMPAI}. Versi lengkap yang bisa disaring ada di "
         "`kelompok_wilayah.html` (folder yang sama), semua baris ada di `kelompok_wilayah.csv`.", "",
         f"Urutan: rumah Jakarta dulu, rumah luar Jakarta selalu di bawahnya (ditandai **luar Jakarta**). Di dalam "
         f"masing-masing: kelas syarat dulu (1 syarat terpenuhi, 2 perlu dicek, 3 di luar komplek, 4 gugur), lalu menit pagi ke "
         f"Manggala Wanabakti (rute mobil OSRM dikali {kom(faktor)}, atau Google Maps kalau sudah dicek). Tanda ~ berarti "
         f"titik perkiraan. Cara bayar hanya dibaca dari teks iklan; \"cash bertahap\" dan \"cash keras\" sering hanya daftar "
         f"pilihan developer, jadi tanyakan rinciannya.", ""]
    for g, nama, ket in KELOMPOK:
        dd = [d for d in data if d["g"] == g]
        n = [sum(1 for d in dd if d["k"] == k) for k in (1, 2, 3, 4)]
        L += [f"## {nama}", "", ket, "",
              f"{len(dd)} rumah sampai 760 jt: {n[0]} syarat terpenuhi, {n[1]} perlu dicek, {n[2]} di luar komplek, "
              f"{n[3]} gugur.", "", "### 15 teratas (tanpa yang gugur)", "",
              "| # | Harga | LT / LB | Lokasi | Ke Manggala pagi | Gerbang tol | Kelas | Cara bayar | Iklan |",
              "|---|---|---|---|---|---|---|---|---|"]
        for d in [d for d in dd if d["k"] < 4][:15]:
            lok = (sel(d["lok"]) + (f" ({sel(d['kel'])})" if d["kel"] else "") + (f", no {d['no']} shortlist" if d["no"] else "")
                   + (", **luar Jakarta**" if d["lj"] and g != "bks" else ""))
            L.append(f"| {d['r']} | {d['rp']} jt | {sel(d['lt']) or '?'} / {sel(d['lb']) or '?'} | {lok} | {mng(d)} | "
                     f"{sel(gt(d))} | {kl[d['k']]} | {', '.join(nama_cb[k] for k in d['cb'])} | {iklan(d)} |")
        cb = [d for d in dd if d["k"] < 4 and d["cb"]]
        if cb:
            L += ["", f"### Yang menyebut cara bayar ke penjual atau developer ({len(cb)} rumah, tanpa yang gugur)", ""]
            for d in cb[:25]:
                L.append(f"- #{d['r']}, {d['rp']} jt, {sel(d['lok'])}: {', '.join(nama_cb[k] for k in d['cb'])}. "
                         f"\"{d['bk']}\" {iklan(d)}")
            if len(cb) > 25:
                L.append(f"- dan {len(cb) - 25} rumah lain, lihat kolom Cara bayar di halaman HTML.")
        L.append("")
    teks = "\n".join(L)
    assert "\u2013" not in teks and "\u2014" not in teks
    (OUT / "kelompok_wilayah.md").write_text(teks, encoding="utf-8")


def kom(x: float) -> str:
    return f"{x:g}".replace(".", ",")


if __name__ == "__main__":
    main()
