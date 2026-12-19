"""Langkah 8b: tandai wilayah fokus dan wilayah yang dikecualikan, lalu hitung jarak ke Tamini Square.

Permintaan pengguna 11 Des 2026:
  - fokus di sekitar Lubang Buaya, Cipayung (jangan terlalu ke selatan sampai Cilangkap), Bambu Apus, yang dekat ke
    Tamini Square dan gerbang tol di sana, atau area seperti Kramat Jati; harga sampai 760 jt (sql/04_kriteria_teks.sql)
  - Jatiwarna, Jatiasih, dan Jatimakmur dikeluarkan (tidak ada bis jemputan ke gerbang tol di sana, dan agak jauh);
    di peta dan tabel ini jadi filter yang aktif secara default

Wilayah diambil dari batas administrasi OpenStreetMap (Overpass, disimpan di cache/overpass):
  fokus       Kecamatan Kramat Jati dan Makasar, plus kelurahan Lubang Buaya, Bambu Apus, Ceger, Cipayung, dan Setu
              di Kecamatan Cipayung (Cilangkap, Munjul, Pondok Ranggon tidak ikut karena lebih ke selatan)
  dikecualikan Kecamatan Jatiasih (Jatiasih, Jatisari, Jatiluhur, Jatimekar, Jatirasa, Jatikramat), kelurahan
              Jatiwarna dan Jatimakmur. OSM belum punya batasnya, jadi dipakai kelurahan terdekat dari titik pusat
              Nominatim (lihat KEL_KECUALI di bawah)
Rumah dengan titik dinilai dari titiknya. Nama wilayah dikecualikan yang tertulis di lokasi atau nama komplek juga
dihitung, karena titik iklan sering hanya perkiraan. Rumah tanpa titik dinilai dari teks lokasinya saja.

Jarak dan waktu ke Tamini Square: rute mobil OSRM (cache/osrm_tamini), waktu dikali faktor macet pagi.
Kolom baru di tabel kandidat: fokus, area_fokus, dikecualikan, area_kecuali, km_tamini, mnt_tamini_pagi.
"""
from __future__ import annotations

import math
import re

from shapely.geometry import LineString, Point
from shapely.ops import polygonize, unary_union

from umum import ambil, con

TAMINI = (-6.2911849, 106.8821037)  # Google Maps "Tamini Square", Pinang Ranti
KOTAK = "-6.37,106.83,-6.23,107.00"  # selatan, barat, utara, timur: cukup untuk Jakarta Timur dan Pondok Gede/Jatiasih
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter"]
OSRM = "https://router.project-osrm.org/table/v1/driving/"
MAKS_KM_LURUS = 12.0  # jarak jalan ke Tamini dihitung untuk rumah dalam jarak lurus ini (dan semua rumah fokus)

# (nama wilayah OSM yang sudah dinormalkan, admin_level): kecamatan = 6, kelurahan = 7
FOKUS = {("kramatjati", "6"): "Kramat Jati", ("makasar", "6"): "Makasar", ("lubangbuaya", "7"): "Lubang Buaya",
         ("bambuapus", "7"): "Bambu Apus", ("ceger", "7"): "Ceger", ("cipayung", "7"): "Cipayung",
         ("setu", "7"): "Setu"}
KECUALI = {("jatiasih", "6"): "Jatiasih", ("jatiwarna", "7"): "Jatiwarna", ("jatimakmur", "7"): "Jatimakmur"}
# OSM tidak punya batas kecamatan/kelurahan Kota Bekasi (dicek 11 Des 2026, Overpass dan Nominatim hanya titik).
# Pengganti: titik pusat kelurahan dari Nominatim; rumah di luar DKI ikut kelurahan yang titik pusatnya paling dekat.
# Daftar ini juga memuat tetangga (Pondok Gede, Pondok Melati, Jatisampurna, Bekasi Selatan, Rawalumbu, perbatasan
# Kabupaten Bogor) supaya rumah di sana tidak ikut terhitung Jatiasih.
KEL_KECUALI = {"Jatiasih": "Jatiasih", "Jatikramat": "Jatiasih", "Jatimekar": "Jatiasih", "Jatiluhur": "Jatiasih",
               "Jatirasa": "Jatiasih", "Jatisari": "Jatiasih", "Jatiwarna": "Jatiwarna", "Jatimakmur": "Jatimakmur"}
KEL_TETANGGA = ["Jatibening", "Jatibening Baru", "Jaticempaka", "Jatiwaringin", "Jatimelati", "Jatimurni",
                "Jatirahayu", "Jatiranggon", "Jatisampurna", "Jatikarya", "Jatiraden", "Jatirangga", "Jakamulya",
                "Jakasetia", "Pekayon Jaya", "Kayuringin Jaya", "Pedurenan", "Cimuning", "Bojong Menteng",
                "Bojong Rawalumbu", "Sepanjang Jaya", "Pengasinan", "Cikiwul", "Bantargebang"]
KEL_BOGOR = ["Cikeas Udik", "Nagrak", "Ciangsana", "Bojong Kulur"]
NOMINATIM = "https://nominatim.openstreetmap.org/search"
# nama di teks lokasi/komplek yang berarti wilayah dikecualikan (kelurahan di Kecamatan Jatiasih ikut)
TEKS_KECUALI = re.compile(r"(?i)\bjati\s*(asih|warna|makmur|sari|luhur|mekar|rasa|kramat)\b")
# titik perkiraan di tengah kelurahan Cipayung sering berasal dari teks "Pondok Ranggon, Cipayung" atau "Cilangkap":
# yang menyebut daerah selatan ini tidak dihitung fokus kalau titiknya hanya perkiraan
TEKS_SELATAN = re.compile(r"(?i)\b(pondok\s*rang+o+n|rang+o+n\s*jaya|cilangkap|munjul|cibubur)\b")
# lokasi yang DIAWALI kelurahan/kecamatan di luar fokus (Ciracas, Pasar Rebo): pin perkiraan di tepi Cipayung tidak
# membuatnya fokus. Hanya awal teks, karena "Cipayung, ..., Ciracas" berarti rumahnya di Cipayung.
# lokasi yang menyebut Depok atau Cimanggis ("Cipayung, Depok"): Cipayung yang dimaksud Cipayung Depok, bukan Jakarta Timur.
# Begitu juga Pamulang dan Tangerang: ada Bambu Apus di Pamulang, Tangerang Selatan (iklan Facebook 20 Des 2026).
TEKS_DEPOK = re.compile(r"(?i)\b(depok|cimanggis|pamulang|tangerang|tangsel)\b")
AWAL_LUAR = re.compile(r"(?i)^\s*(kelapa\s*dua\s*wetan|ciracas|kalisari|cijantung|pasar\s*rebo|gedong|cibubur)\b")
TEKS_FOKUS = re.compile(r"(?i)\b(kramat\s*jati|makasar|pinang\s*ranti|halim|cililitan|cawang|batu\s*ampar|"
                        r"balekambang|bale\s*kambang|condet|kampung\s*tengah|lubang\s*buaya|bambu\s*apus|ceger)\b")


def norm(s: str) -> str:
    return re.sub(r"[^a-z]", "", (s or "").lower())


def wilayah_osm() -> tuple[dict, dict]:
    nama = "Kramat Jati|Makasar|Lubang Buaya|Bambu Apus|Ceger|Cipayung|Setu|Jati ?[Aa]sih|Jati ?[Ww]arna|Jati ?[Mm]akmur"
    q = (f'[out:json][timeout:180];relation["boundary"="administrative"]["admin_level"~"^(6|7)$"]'
         f'["name"~"^({nama})$"]({KOTAK});out geom;')
    data = None
    for url in OVERPASS:
        data = ambil(url, kelompok="overpass", post=q, jeda=5, timeout=300)
        if data and data.get("elements"):
            break
    if not data or not data.get("elements"):
        raise SystemExit("Overpass tidak menjawab. Coba lagi nanti.")
    fokus, kecuali = {}, {}
    for el in data["elements"]:
        tag = el.get("tags", {})
        kunci = (norm(tag.get("name", "")), tag.get("admin_level", ""))
        if kunci not in FOKUS and kunci not in KECUALI:
            continue
        garis = [LineString([(p["lon"], p["lat"]) for p in m["geometry"]]) for m in el.get("members", [])
                 if m.get("type") == "way" and m.get("role") in ("outer", "") and len(m.get("geometry") or []) >= 2]
        poli = unary_union(list(polygonize(unary_union(garis))))
        if poli.is_empty:
            continue
        # nama yang sama di tempat lain (Cipayung Depok, Setu Kab. Bekasi): pilih yang titik tengahnya di Jakarta Timur
        cx, cy = poli.centroid.x, poli.centroid.y
        if kunci in FOKUS and not (106.84 < cx < 106.93 and -6.35 < cy < -6.24):
            continue
        if kunci in KECUALI and not (106.90 < cx < 107.00 and -6.35 < cy < -6.24):
            continue
        tujuan = fokus if kunci in FOKUS else kecuali
        nama = FOKUS.get(kunci) or KECUALI[kunci]
        tujuan[nama] = poli.union(tujuan[nama]) if nama in tujuan else poli
    kurang = set(FOKUS.values()) - set(fokus) | set(KECUALI.values()) - set(kecuali)
    if kurang:
        print("  peringatan: batas wilayah tidak ketemu di OSM:", ", ".join(sorted(kurang)))
    return fokus, kecuali


def pusat_kelurahan() -> dict[str, tuple[tuple[float, float], str]]:
    """nama kelurahan -> ((lat, lon), wilayah dikecualikan atau ''), dari Nominatim (disimpan di cache/nominatim)."""
    hasil = {}
    daftar = [(n, "Kota Bekasi") for n in list(KEL_KECUALI) + KEL_TETANGGA] + [(n, "Kabupaten Bogor") for n in KEL_BOGOR]
    for nama, kota in daftar:
        data = ambil(NOMINATIM, {"q": f"{nama}, {kota}", "format": "json", "limit": 1, "countrycodes": "id"},
                     kelompok="nominatim", jeda=1.2)
        if not data:
            print(f"  Nominatim tidak menemukan {nama}, {kota}")
            continue
        lat, lon = float(data[0]["lat"]), float(data[0]["lon"])
        if not (-6.40 < lat < -6.20 and 106.85 < lon < 107.05):
            print(f"  {nama}: titik Nominatim di luar kotak ({lat:.4f}, {lon:.4f}), dilewati")
            continue
        hasil[nama] = ((lat, lon), KEL_KECUALI.get(nama, ""))
    return hasil


def km_lurus(a: tuple[float, float], b: tuple[float, float]) -> float:
    dy = (a[0] - b[0]) * 111.0
    dx = (a[1] - b[1]) * 111.0 * math.cos(math.radians(a[0]))
    return (dx * dx + dy * dy) ** 0.5


def ke_tamini(titik: list[tuple[float, float]]) -> dict[tuple[float, float], tuple[float, float]]:
    """(lat, lon) -> (km jalan, menit tanpa macet) ke Tamini Square, 99 titik per permintaan OSRM."""
    hasil = {}
    for i in range(0, len(titik), 99):
        bagian = titik[i:i + 99]
        koordinat = [f"{lo:.5f},{la:.5f}" for la, lo in bagian] + [f"{TAMINI[1]:.6f},{TAMINI[0]:.6f}"]
        data = ambil(OSRM + ";".join(koordinat), {"sources": ";".join(str(x) for x in range(len(bagian))),
                                                  "destinations": str(len(bagian)),
                                                  "annotations": "duration,distance"}, kelompok="osrm_tamini", jeda=2.0)
        if not data or data.get("code") != "Ok":
            print(f"  OSRM gagal untuk kelompok {i // 99 + 1}, dilewati (jalankan ulang untuk mencoba lagi)")
            continue
        for t, dur, jar in zip(bagian, data["durations"], data["distances"]):
            if dur[0] is not None:
                hasil[t] = (jar[0] / 1000, dur[0] / 60)
    return hasil


def main() -> None:
    c = con()
    fokus, kecuali = wilayah_osm()
    pusat = pusat_kelurahan() if len(kecuali) < len(KECUALI) else {}
    faktor = float(c.execute("SELECT nilai FROM parameter WHERE nama = 'faktor_macet_pagi'").fetchone()[0])
    rows = c.execute("""SELECT id_rumah, lat, lon, coalesce(lokasi, '') || ' ' || coalesce(komplek, ''),
                               coalesce(di_dki, false), ketepatan = 'perkiraan', coalesce(judul, '')
                        FROM kandidat""").fetchall()
    tanda = {}
    for i, lat, lon, teks, dki, kira, judul in rows:
        area_f = area_k = ""
        if lat is not None:
            p = Point(lon, lat)
            area_f = next((n for n, g in fokus.items() if g.contains(p)), "")
            area_k = next((n for n, g in kecuali.items() if g.contains(p)), "")
            if not area_k and not dki and pusat:
                nama, (pt, kec) = min(pusat.items(), key=lambda kv: km_lurus((lat, lon), kv[1][0]))
                if kec and km_lurus((lat, lon), pt) <= 3.0:
                    area_k = f"{kec} (kelurahan terdekat {nama})"
        elif m := TEKS_FOKUS.search(teks):
            area_f = m[1].title() + " (dari teks lokasi)"
        if not area_k and (m := TEKS_KECUALI.search(teks)):
            kel = "Jati" + m[1].lower()
            area_k = f"{KEL_KECUALI.get(kel, kel)} ({kel}, dari teks lokasi)" if KEL_KECUALI.get(kel, kel) != kel \
                else f"{kel} (dari teks lokasi)"
        if area_k or (area_f and (kira or lat is None)
                      and (TEKS_SELATAN.search(teks + " " + judul) or AWAL_LUAR.match(teks)
                           or TEKS_DEPOK.search(teks + " " + judul))):
            area_f = ""
        tanda[i] = (area_f, area_k)

    # jarak jalan ke Tamini Square: rumah fokus dan rumah yang cukup dekat, koordinat dibulatkan supaya cache terpakai
    titik = sorted({(round(lat, 5), round(lon, 5)) for i, lat, lon, _, _, _, _ in rows if lat is not None
                    and (tanda[i][0] or km_lurus((lat, lon), TAMINI) <= MAKS_KM_LURUS)})
    jarak = ke_tamini(titik)
    baris = []
    for i, lat, lon, _, _, _, _ in rows:
        area_f, area_k = tanda[i]
        j = jarak.get((round(lat, 5), round(lon, 5))) if lat is not None else None
        baris.append((i, bool(area_f), area_f, bool(area_k), area_k, round(j[0], 1) if j else None,
                      round(j[1] * faktor) if j else None))
    c.execute("""CREATE OR REPLACE TABLE fokus_rumah (id_rumah VARCHAR, fokus BOOLEAN, area_fokus VARCHAR,
                 dikecualikan BOOLEAN, area_kecuali VARCHAR, km_tamini DOUBLE, mnt_tamini_pagi DOUBLE)""")
    c.executemany("INSERT INTO fokus_rumah VALUES (?, ?, ?, ?, ?, ?, ?)", baris)
    for kol, tipe in [("fokus", "BOOLEAN"), ("area_fokus", "VARCHAR"), ("dikecualikan", "BOOLEAN"),
                      ("area_kecuali", "VARCHAR"), ("km_tamini", "DOUBLE"), ("mnt_tamini_pagi", "DOUBLE")]:
        c.execute(f"ALTER TABLE kandidat ADD COLUMN IF NOT EXISTS {kol} {tipe}")
    c.execute("""UPDATE kandidat SET fokus = f.fokus, area_fokus = f.area_fokus, dikecualikan = f.dikecualikan,
                 area_kecuali = f.area_kecuali, km_tamini = f.km_tamini, mnt_tamini_pagi = f.mnt_tamini_pagi
                 FROM fokus_rumah f WHERE f.id_rumah = kandidat.id_rumah""")
    print("wilayah OSM:", "fokus", sorted(fokus), "| dikecualikan", sorted(kecuali),
          f"| titik pusat kelurahan Bekasi/Bogor: {len(pusat)}")
    print(c.execute("""SELECT count(*) FILTER (fokus), count(*) FILTER (dikecualikan),
                              count(*) FILTER (fokus AND status = 'lolos semua'),
                              count(*) FILTER (fokus AND status = 'perlu dicek'), count(km_tamini)
                       FROM kandidat WHERE duplikat_dari IS NULL""").fetchone(),
          "= rumah fokus, dikecualikan, fokus lolos semua, fokus perlu dicek, punya jarak ke Tamini")


if __name__ == "__main__":
    main()
