"""Rumah bernomor: SD Cambridge terdekat, transportasi umum terdekat, dan mal terdekat.

Dijalankan sesudah jalankan_semua.py (membaca nomor rumah dari 09_hasil.hitung_nomor dan label dari tabel bernomor
di shortlist_rumah.md). Hasil:
  output/fasilitas_bernomor.csv
  bagian "Sekolah Cambridge, transportasi umum, dan mal" di shortlist_rumah.md (di antara penanda fasilitas)

Sumber:
  - data/sekolah_cambridge.csv: SD sekitar Jakarta Timur dari direktori resmi "Find a Cambridge school"
    (cambridgeinternational.org, Indonesia: Jakarta, Bekasi, Depok, Bogor, diambil 19 Des 2026), ditambah sekolah yang
    menyebut Cambridge tetapi tidak ada di direktori (status "klaim"). Biaya dari biayasekolah.id lewat peta sekolah.
  - Stasiun KRL/LRT/MRT, halte busway, halte bus TransJakarta dan Mikrotrans (JakLingko), dan mal: tile OSM folder 45
    (45_cek_lokasi_rumah/docs/data/t, dari ekstrak Geofabrik 6 Des 2026).

Jarak:
  - sekolah dan mal: rute mobil OSRM (router.project-osrm.org); menit sekolah dikali faktor macet pagi 2,4
  - stasiun dan halte: rute jalan kaki (routing.openstreetmap.de/routed-foot)
  Kandidat dipilih dulu dengan garis lurus (beberapa terdekat per jenis), lalu jarak rute dihitung lewat tabel OSRM.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import math
import re
from datetime import date

from umum import HERE, ROOT, ambil, con

FAKTOR_MACET = 2.4
TILE = ROOT / "45_cek_lokasi_rumah" / "docs" / "data" / "t"
MOBIL = "https://router.project-osrm.org/table/v1/driving/"
JALAN = "https://routing.openstreetmap.de/routed-foot/table/v1/driving/"
MD = HERE / "shortlist_rumah.md"
MULAI, AKHIR = "<!-- fasilitas:mulai -->", "<!-- fasilitas:akhir -->"
BUKAN_MAL = re.compile(r"travoy|ruko|jagoanhelm|grabbike|shelter|official|rabbani|ramayana|amboja|lotte mart", re.I)
BUKAN_HALTE = re.compile(r"\bpool\b", re.I)
SEKOLAH_DEKAT_KM = 5.0
BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
         "November", "Desember"]
SPP_MENENGAH = 5.0   # jt per bulan; sekolah dengan SPP diketahui sampai angka ini dianggap "SPP sampai 5 jt"


def km_lurus(a, b) -> float:
    p = math.pi / 180
    return 6371 * math.hypot((b[1] - a[1]) * p * math.cos((a[0] + b[0]) / 2 * p), (b[0] - a[0]) * p)


def muat_nomor(c) -> dict[str, int]:
    spec = importlib.util.spec_from_file_location("hasil", HERE / "09_hasil.py")
    h = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(h)
    return dict(h.hitung_nomor(c))


def muat_label() -> dict[int, str]:
    """Label rumah dari tabel bernomor di shortlist_rumah.md (| No | Rumah | ...)."""
    label = {}
    for baris in MD.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\| (\d+) \| ([^|]+?) \|", baris)
        if m and int(m.group(1)) not in label:
            label[int(m.group(1))] = m.group(2).strip()
    return label


def muat_titik() -> dict[str, list[tuple]]:
    """(lat, lon, nama) per jenis: lrt, krl, mrt, brt, bus, mal."""
    hasil = {k: [] for k in ("lrt", "krl", "mrt", "brt", "bus", "mal")}
    for f in TILE.glob("*.json"):
        p = json.loads(f.read_text(encoding="utf-8"))["p"]
        for la, lo, nama, jenis in p.get("rail", []):
            if jenis in ("LRT", "KRL", "MRT"):
                hasil[jenis.lower()].append((la, lo, nama))
        for la, lo, nama, _ in p.get("brt", []):
            if not BUKAN_HALTE.search(nama):
                hasil["brt"].append((la, lo, nama))
        for la, lo, nama, jenis in p.get("bus", []):
            if jenis in ("TransJakarta", "Mikrotrans") and not BUKAN_HALTE.search(nama or ""):
                hasil["bus"].append((la, lo, nama or "halte tanpa nama"))
        for la, lo, nama, jenis in p.get("mall", []):
            if jenis == "mall" and not BUKAN_MAL.search(nama):
                hasil["mal"].append((la, lo, nama))
    return hasil


def tabel(url: str, asal: list[tuple], tujuan: list[tuple], kelompok: str) -> list[list[tuple]]:
    """Matriks (meter, detik) asal x tujuan. None kalau rute tidak ketemu."""
    titik = asal + tujuan
    koordinat = ";".join(f"{lo:.6f},{la:.6f}" for la, lo, *_ in titik)
    data = ambil(url + koordinat, {"sources": ";".join(str(i) for i in range(len(asal))),
                                   "destinations": ";".join(str(len(asal) + j) for j in range(len(tujuan))),
                                   "annotations": "duration,distance"}, kelompok=kelompok, jeda=2.0)
    if not data or data.get("code") != "Ok":
        raise SystemExit(f"OSRM {kelompok} gagal, jalankan ulang nanti")
    return [[(d, t) for d, t in zip(bd, bt)] for bd, bt in zip(data["distances"], data["durations"])]


def terdekat(rumah: list[dict], daftar: list[tuple], n: int, url: str, kelompok: str, kunci: str) -> None:
    """Isi r[kunci] = [(meter, detik, item), ...] urut jarak rute, untuk n kandidat garis lurus terdekat."""
    for i in range(0, len(rumah), 12):
        bagian = rumah[i:i + 12]
        calon = {}
        for r in bagian:
            urut = sorted(daftar, key=lambda x: km_lurus((r["lat"], r["lon"]), x[:2]))[:n]
            r["_calon"] = urut
            for x in urut:
                calon.setdefault((x[0], x[1], x[2]), x)
        tujuan = list(calon.values())
        m = tabel(url, [(r["lat"], r["lon"]) for r in bagian], tujuan, kelompok)
        indeks = {(x[0], x[1], x[2]): j for j, x in enumerate(tujuan)}
        for r, baris in zip(bagian, m):
            hasil = []
            for x in r.pop("_calon"):
                d, t = baris[indeks[(x[0], x[1], x[2])]]
                if d is not None:
                    hasil.append((d, t, x))
            r[kunci] = sorted(hasil, key=lambda z: z[0])


def angka(x: float, desimal: int = 1) -> str:
    return f"{x:.{desimal}f}".replace(".", ",")


def jarak_jalan(z) -> str:
    if not z:
        return "?"
    d, t, x = z[0]
    teks = f"{d:.0f} m" if d < 1000 else f"{angka(d / 1000)} km"
    return f"{x[2]} {teks}"


def main() -> None:
    c = con(read_only=True)
    nomor = muat_nomor(c)
    label = muat_label()
    ids = list(nomor)
    baris = c.execute(f"""SELECT id_rumah, lat, lon, ketepatan, rp, lt, lb, k_komplek, area_fokus, link
                          FROM kandidat WHERE id_rumah IN ({','.join('?' * len(ids))})""", ids).fetchall()
    kolom = ["id", "lat", "lon", "ketepatan", "rp", "lt", "lb", "k_komplek", "area", "link"]
    rumah = sorted((dict(zip(kolom, b)) for b in baris if b[1] is not None), key=lambda r: nomor[r["id"]])
    for r in rumah:
        r["no"] = nomor[r["id"]]
        r["nama"] = label.get(r["no"], r["area"] or "")

    with open(HERE / "data" / "sekolah_cambridge.csv", encoding="utf-8") as f:
        sekolah = [(float(s["lat"]), float(s["lon"]), s["nama"], s) for s in csv.DictReader(f)]
    titik = muat_titik()
    print("titik:", {k: len(v) for k, v in titik.items()}, "| SD Cambridge:", len(sekolah))

    terdekat(rumah, sekolah, 8, MOBIL, "osrm_cambridge", "sek")
    murah = [x for x in sekolah if x[3]["status"] == "resmi" and x[3]["spp_jt_bulan"]
             and float(x[3]["spp_jt_bulan"]) <= SPP_MENENGAH]
    terdekat(rumah, murah, 4, MOBIL, "osrm_cambridge", "sek_murah")
    terdekat(rumah, titik["mal"], 4, MOBIL, "osrm_mal", "mal")
    for k, n in (("lrt", 4), ("krl", 3), ("brt", 5), ("bus", 8)):
        terdekat(rumah, titik[k], n, JALAN, f"osrm_jalan_{k}", k)
    for r in rumah:
        mrt = min(titik["mrt"], key=lambda x: km_lurus((r["lat"], r["lon"]), x[:2]))
        r["mrt"] = (mrt[2], km_lurus((r["lat"], r["lon"]), mrt[:2]))
        resmi = [z for z in r["sek"] if z[2][3]["status"] == "resmi"]
        r["resmi"] = resmi[0] if resmi else None
        r["murah"] = r["sek_murah"][0] if r["sek_murah"] else None
        r["dekat"] = [z for z in r["sek"] if z[0] <= SEKOLAH_DEKAT_KM * 1000]

    tulis_csv(rumah)
    tulis_md(rumah, sekolah)


def tulis_csv(rumah: list[dict]) -> None:
    kepala = ["no", "id_rumah", "rumah", "harga_jt", "lt", "lb", "komplek", "ketepatan_titik", "lat", "lon",
              "sd_cambridge_resmi_terdekat", "km_ke_sd_cambridge_resmi", "menit_pagi_ke_sd_cambridge_resmi",
              "sd_cambridge_spp_sampai_5jt_terdekat", "km_ke_sd_cambridge_spp_sampai_5jt", "sd_cambridge_dalam_5km", "lrt_terdekat", "m_jalan_ke_lrt", "krl_terdekat", "m_jalan_ke_krl",
              "busway_terdekat", "m_jalan_ke_busway", "halte_bus_jaklingko_terdekat", "m_jalan_ke_halte_bus",
              "mrt_terdekat", "km_lurus_ke_mrt", "mal_terdekat", "km_ke_mal", "link"]
    with open(HERE / "output" / "fasilitas_bernomor.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(kepala)
        for r in rumah:
            res = r["resmi"]
            first = lambda k: r[k][0] if r[k] else (None, None, (None, None, ""))  # noqa: E731
            w.writerow([r["no"], r["id"], r["nama"], round(r["rp"] / 1e6) if r["rp"] else "", r["lt"], r["lb"],
                        r["k_komplek"], r["ketepatan"], r["lat"], r["lon"],
                        res[2][2] if res else "", round(res[0] / 1000, 2) if res else "",
                        round(res[1] / 60 * FAKTOR_MACET) if res else "",
                        r["murah"][2][2] if r["murah"] else "", round(r["murah"][0] / 1000, 2) if r["murah"] else "",
                        "; ".join(f"{z[2][2]} {z[0] / 1000:.1f} km" + (" (klaim)" if z[2][3]["status"] == "klaim" else "")
                                  for z in r["dekat"]),
                        first("lrt")[2][2], round(first("lrt")[0] or 0), first("krl")[2][2], round(first("krl")[0] or 0),
                        first("brt")[2][2], round(first("brt")[0] or 0), first("bus")[2][2], round(first("bus")[0] or 0),
                        r["mrt"][0], round(r["mrt"][1], 1), first("mal")[2][2],
                        round((first("mal")[0] or 0) / 1000, 2), r["link"]])


def sel_sekolah(z) -> str:
    if not z:
        return "?"
    d, t, x = z
    tanda = " (klaim)" if x[3]["status"] == "klaim" else ""
    spp = f", SPP {angka(float(x[3]['spp_jt_bulan']))} jt" if x[3]["spp_jt_bulan"] else ""
    return f"{x[2]}{tanda} {angka(d / 1000)} km, {round(t / 60 * FAKTOR_MACET)} mnt{spp}"


def tulis_md(rumah: list[dict], sekolah: list[tuple]) -> None:
    urut = sorted(rumah, key=lambda r: (r["resmi"][0] if r["resmi"] else 9e9, r["no"]))
    def kelas(r):
        d = r["resmi"][0] / 1000 if r["resmi"] else 99
        return "sampai 3 km" if d <= 3 else ("3 sampai 6 km" if d <= 6 else "lebih dari 6 km")
    n_kelas = {k: sum(1 for r in rumah if kelas(r) == k) for k in ("sampai 3 km", "3 sampai 6 km", "lebih dari 6 km")}
    dipakai = {}
    for r in rumah:
        for z in r["sek"][:3]:
            dipakai[z[2][2]] = z[2][3]
        if r["murah"]:
            dipakai[r["murah"][2][2]] = r["murah"][2][3]
    mrt_min = min(rumah, key=lambda r: r["mrt"][1])

    L = [MULAI, "", "## Sekolah Cambridge, transportasi umum, dan mal (rumah bernomor)", ""]
    hari = date.today()
    L.append(
        f"Untuk {len(rumah)} rumah bernomor di wilayah fokus: SD berkurikulum Cambridge terdekat (prioritas), stasiun "
        f"dan halte terdekat, dan mal terdekat. Dihitung {hari.day} {BULAN[hari.month - 1]} {hari.year} dengan "
        "`fasilitas_bernomor.py`; angka lengkap ada di `fasilitas_bernomor.csv` (folder output kalau dijalankan "
        "sendiri). Hampir semua titik rumah masih perkiraan, jadi jarak bisa meleset satu sampai dua kilometer.")
    L.append("")
    L.append(
        f"Jarak ke SD Cambridge yang terdaftar resmi, lewat jalan: {n_kelas['sampai 3 km']} rumah sampai 3 km, "
        f"{n_kelas['3 sampai 6 km']} rumah 3 sampai 6 km, {n_kelas['lebih dari 6 km']} rumah lebih dari 6 km. "
        f"MRT tidak ada yang dekat: yang terdekat {mrt_min['mrt'][0]}, sekitar {angka(mrt_min['mrt'][1], 0)} km garis "
        "lurus dari rumah terdekatnya (lewat jalan lebih jauh), jadi MRT tidak dimasukkan ke tabel.")
    L.append("")
    L.append("### SD Cambridge di sekitar wilayah fokus")
    L.append("")
    L.append("\"Resmi\" artinya terdaftar di direktori Find a Cambridge school (cambridgeinternational.org). \"Klaim\" "
             "artinya sekolah atau artikel menyebut Cambridge, tetapi tidak ada di direktori. Biaya dari biayasekolah.id "
             "dan bisa sudah berubah.")
    L.append("")
    L.append("| Sekolah | Lokasi | Status | SD | Biaya |")
    L.append("|---|---|---|---|---|")
    for x in sekolah:
        s = x[3]
        if s["nama"] in dipakai:
            L.append(f"| {s['nama']} | {s['alamat']} | {s['status']} | "
                     f"{'ada' if s['sd'] == 'ya' else 'belum dicek'} | {s['biaya']} |")
    L.append("")
    L.append("### Rumah bernomor, urut dari SD Cambridge resmi terdekat")
    L.append("")
    L.append("Sekolah dan mal: rute mobil OSRM, menit pagi dikali faktor macet 2,4. Stasiun dan halte: rute jalan kaki. "
             "Kolom \"Halte bus\" adalah halte TransJakarta non-busway atau Mikrotrans (JakLingko) yang tercatat di "
             "OpenStreetMap; Mikrotrans juga bisa disetop di sepanjang trayeknya.")
    L.append("")
    L.append("| No | Rumah | Harga | SD Cambridge resmi terdekat | Resmi dengan SPP sampai 5 jt | "
             "SD Cambridge lain dalam 5 km | LRT | Busway | Halte bus | KRL | Mal terdekat |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in urut:
        sudah = {z[2][2] for z in (r["resmi"], r["murah"]) if z}
        lain = [z for z in r["dekat"] if z[2][2] not in sudah]
        lain_teks = ", ".join(f"{z[2][2]}{' (klaim)' if z[2][3]['status'] == 'klaim' else ''} {angka(z[0] / 1000)} km"
                              for z in lain) or "-"
        mal = r["mal"][0] if r["mal"] else None
        mal_teks = f"{mal[2][2]} {angka(mal[0] / 1000)} km" if mal else "?"
        harga = f"{round(r['rp'] / 1e6)} jt" if r["rp"] else "?"
        komplek = " (luar komplek)" if r["k_komplek"] == "tidak" else ""
        murah = "sama" if r["murah"] and r["resmi"] and r["murah"][2][2] == r["resmi"][2][2] else sel_sekolah(r["murah"])
        L.append(f"| {r['no']} | {r['nama']}{komplek} | {harga} | {sel_sekolah(r['resmi'])} | {murah} | {lain_teks} | "
                 f"{jarak_jalan(r['lrt'])} | {jarak_jalan(r['brt'])} | {jarak_jalan(r['bus'])} | "
                 f"{jarak_jalan(r['krl'])} | {mal_teks} |")
    L += ["", AKHIR]
    blok = "\n".join(L)

    teks = MD.read_text(encoding="utf-8")
    if MULAI in teks:
        teks = re.sub(re.escape(MULAI) + r".*?" + re.escape(AKHIR), lambda _: blok, teks, flags=re.S)
    else:
        jangkar = "## Rumah baru dari pembaruan"
        i = teks.index(jangkar)
        teks = teks[:i] + blok + "\n\n" + teks[i:]
    MD.write_text(teks, encoding="utf-8")
    print("ditulis:", MD.name, "dan output/fasilitas_bernomor.csv")


if __name__ == "__main__":
    main()
