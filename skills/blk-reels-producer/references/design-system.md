# BLK MAGELANG — REELS DESIGN SYSTEM (9:16 PORTRAIT)

Gunakan spesifikasi ini sebagai standar visual wajib untuk seluruh komposisi video Instagram Reels (`1080x1920`, `9:16`, `60 fps` final / `30 fps` draft) bergaya motion graphics & tipografi kinetik.

---

## 1. Color Palette & 3-Zone Radial Gradient (ANTI-LATAR POLOS)

**Aturan Wajib:** Jangan pernah memakai background warna solid/datar. Pecah latar setiap scene menjadi **3 zona radial gradient** (`spotlight` di tengah-atas, `midtone` di tengah, `vignette` di tepi/sudut) + lapisan *subtle noise/grain* (opacity `0.03–0.05`).

**Pola Transisi:** Seling-seling tema **Gelap → Terang → Gelap → Terang** antar *scene* (tiap 3–5 detik) untuk *pattern interrupt*.

### A. Tema Gelap — `Electric Cobalt` (Default Hook / Jadwal)
- **Spotlight (Pusat Cahaya):** `#3B82F6`
- **Midtone (Warna Utama):** `#1D4ED8`
- **Vignette (Tepi & Sudut):** `#1E3A8A`
- **Shape / Halo Belakang Objek:** `#93C5FD` (glow/transparan 15%–25%)
- **Teks Utama:** `#FFFFFF`
- **Teks Sekunder / Sublabel:** `#DBEAFE`
- **Teks di Dalam Badge Kuning/Putih:** `#1E3A8A`
- **CSS Reference:**
  `background: radial-gradient(circle at 50% 38%, #3B82F6 0%, #1D4ED8 48%, #1E3A8A 100%);`

### B. Tema Terang — `Cloud Mist` (Default Kejuruan / Detail / CTA)
- **Spotlight (Pusat Cahaya):** `#F8FAFC`
- **Midtone (Warna Utama):** `#EEF2F6`
- **Vignette (Tepi & Sudut):** `#DCE4EE`
- **Shape / Arch Belakang Objek:** `#2563EB` (solid/translucent untuk kontras tinggi)
- **Teks Utama:** `#1E3A8A`
- **Headline / Aksen Teks:** `#1D4ED8`
- **Teks di Dalam Kartu Gelap:** `#FFFFFF`
- **CSS Reference:**
  `background: radial-gradient(circle at 50% 42%, #F8FAFC 0%, #EEF2F6 52%, #DCE4EE 100%);`

### C. Aksen Bersama (Terkunci di Kedua Tema)
- **Accent Yellow (Highlight / Pill Badge Utama):** `#FACC15` (teks: `#1E3A8A`)
- **Accent Coral Orange (Urgensi / Batas Daftar / CTA / Tab):** `#FF6B35` (teks: `#FFFFFF`)
- **Surface Card (Glass / Elevated):**
  - Di tema gelap: `rgba(255, 255, 255, 0.10)` + border `1px solid rgba(255, 255, 255, 0.22)`
  - Di tema terang: `#FFFFFF` + border `1px solid rgba(30, 58, 138, 0.12)` + soft shadow `0 18px 40px rgba(30, 58, 138, 0.10)`

### D. Tema Opsional (Hanya Jika Diminta Eksplisit)
- **Petrol Klasik:** Spotlight `#4E85AA` | Midtone `#2B4D66` | Vignette `#1A3144` | Aksen `#C87A4B` & `#F4F2EA`
- **Krem Klasik:** Spotlight `#FAF8F3` | Midtone `#EDEAE2` | Vignette `#CFC2AD` | Aksen `#C87A4B` & Teks `#2B4D66`

---

## 2. Canvas & Instagram Reels Safe Zone (`1080 × 1920`, `v1.7.0`)

Seluruh teks utama, judul, subtitle, kartu, dan tombol CTA **WAJIB** mengikuti layout presisi Instagram Reels berikut:

- **Top Margin (`0px – 211px` / `11%` Atas):** **KOSONG BERSIH.** Dilarang merender logo, judul, atau elemen penting di atas `11%`.
- **Judul Statis (Atas):** Diposisikan di **`top: 11%` (`211px`), `left: 6%` (`65px`)**, dengan ukuran kompak (~15% lebih kecil: eyebrow pill `24px`, headline `46px` maks 2 baris, bar aksen `6px`).
- **Subtitle Dinamis (Bawah):** Diposisikan di **`bottom: 15%` (`y <= 1632px`)**, **rata tengah (`cx = 540px`)**, **`max-width: 78%` (`842px`)** agar aman dari tombol Like/Share kanan & caption bawah; **maksimal 2 baris** dengan **padding kotak tipis (`18×7px`, radius `16px`)** dan tanpa tanda koma/titik ujung kalimat.
- **Bottom Margin (`1632px – 1920px` / `15%` Bawah):** **KOSONG BERSIH.**
- **Right UI Margin (`x > 961px`, khusus area `y > 960px`):** Hindari teks/tombol menabrak ikon Like/Comment/Share/Save Instagram.
- **Kolase Foto Landscape (`"fit": "collage"`):** Saat tersedia foto/video `16:9` landscape, tampilkan **2–3 foto sekaligus ditumpuk vertikal penuh** (`1080×633` untuk 3 foto, `1080×955` untuk 2 foto) dibanding satu foto kecil ber-bar blur.
- **Toggle Wajib di Schema:**
  - `showSafeZoneGuides: boolean` (default `true` saat preview, wajib `false` saat render final).
  - `showFooterContact: boolean` (default `false`; jika `true`, tampilkan di atas `bottom: 21%`).

---

## 3. Tipografi & Hierarki Konten

- **Font Display / Headline / Angka Besar:** `Plus Jakarta Sans` (Weight `800` ExtraBold & `700` Bold, `letter-spacing: -0.03em`, `line-height: 1.05`).
- **Font Label / Eyebrow / Pill Badge:** `Space Grotesk` (Weight `700` Bold, uppercase, `letter-spacing: 0.08em`).
- **Skala Ukuran (`1080x1920`):**
  - Eyebrow / Pill Badge: `28px – 34px`
  - Headline Utama: `84px – 112px`
  - Angka Tanggal / Statistik Raksasa: `96px – 136px`
  - Body / Subjudul Kartu: `38px – 46px`
- **Headline Budget:** Maksimal **2 baris (2–4 kata inti)** per *scene*. Turunkan informasi pendukung (nama batch, durasi, kategori) ke *eyebrow* atau *pill badge* terpisah agar terbaca dalam <1,5 detik.

---

## 4. Gaya Desain, Layout & Fisika Animasi (Reels Factory Style)

- **Kurva Easing Utama:** `Easing.out(Easing.exp)` untuk semua *slide-up*, *scale-pop*, dan perpindahan kartu (menyentak cepat lalu melambat halus — hindari *linear* atau *fade-in* lambat).
- **Sinkronisasi Beat (`useBeat` — Khusus Overlay):** Elemen lingkaran halo, badge urgensi, dan tombol CTA berdenyut sangat tipis (`scale 1.0 → 1.05`, rotasi `±1.5deg`) mengikuti BPM musik.
- **Gerak Video Sinematik Bebas *Jedut-Jedut* (`v1.9.0`, `video_beat_pump: false`):** **Dilarang** memasang efek zoom *jedut-jedut* / *beat-pump* pada klip video selama `music_break`. Gunakan gerak sinematik halus: **`slowmo`** (`0.62x` otomatis pada footage `>=48fps` / `0.80x` pada `30fps`), **`fast`** (`1.40x`), **`static`** (diam bersih), `in`/`out` lembut (`3–3.8%`), serta dukungan `"speed"` manual (`0.50x–2.00x`).
- **Tipografi Kinetik (`useVoice`):** Kata muncul atau berganti warna ke `#FACC15` (di latar gelap) / `#FF6B35` (di latar terang) tepat saat diucapkan di VO (`timestamps.json`).
- **Transisi Antar Scene Bervariasi (`v1.10.0`, Anti-Monotoni):** Gunakan `"transition": "auto"` atau pilih beragam dari 31 transisi editorial terkurasi (`smooth*`, `cover*`, `reveal*`, `zoomin`, `hblur`, `*wind`, `diag*`, `vertopen`/`horzopen`, `fadewhite`/`fadeblack`/`fadefast`, `slide*`, atau `"cut"`). **Hindari** mengulang 4 transisi `slide`/`wipe` yang sama sepanjang video dan hindari `dissolve` lambat (`> 0.30s`).
- **Komposisi Objek / Cutout:**
  - Gunakan cutout PNG transparan atau ilustrasi vektor bersih di depan *shape/arch* kontras (khusus **Mode Motion Graphics** yang memakai 3-zone radial gradient penuh).
  - Untuk **Mode Dokumentasi Kegiatan (`v1.11.0`):**
    - **Tanpa Overlay Biru/Putih Transparan (`edge_scrim: false`):** Jangan menutupi video asli dengan *wash*/gradasi biru atau putih transparan.
    - **Color Grading Sinematik Seragam Anti-Blontang Multi-Kamera:** Seluruh klip (VO, `music_break`, foto tunggal, maupun tiap panel kolase) dinormalisasi ke **BT.709 TV range (`16–235`)** terlebih dulu, lalu melewati **konvergensi 6 metrik (`YLOW`, `YAVG`, `YHIGH`, `UAVG`, `VAVG`, `SATAVG`)** + *white balance* chroma (`±14` YUV) + *warm editorial cinema tint* (`U=-2.2, V=+2.4`) + S-curve/contrast/vignette identik. Klip/foto landscape diutamakan memakai `"fit": "collage"` (2–3 foto ditumpuk penuh dengan *head-safe crop* `v_bias=0.30`) atau `"fit": "framed"` + `"trim_top_px"`.
    - **Backdrop Chip Ringkas, Exit Animation & Dark Frosted CTA:** Headline (maks 2 baris) dibungkus *rounded dark frosted chip* rapat (`#0F172A @ 84%`, aksen bar vertikal kiri `6px` kuning/coral) dengan animasi masuk `Easing.out(Easing.exp)` dan keluar halus (`0.15s`). Kartu CTA penutup menggunakan **dark frosted glass ringkas** (`y=960–1540`, lebar `78%`) agar wajah peserta di atasnya tetap terlihat jelas.
    - **Desain Caption Seragam dari `0:00` hingga Akhir + Micro-Pop:** Seluruh blok VO menggunakan **satu desain caption konsisten**: *rounded dark chip* tipis (`#0F172A @ 85%`, pad `18×7px`, radius `16px`, maks 2 baris, `max-width 78%`, `bottom 15%`), `Plus Jakarta Sans ExtraBold` (`40px`), teks `#FFFFFF` dengan kata aktif **`#FACC15`** ber-*micro-pop* (`1.07x`). Saat `music_break`, caption otomatis disembunyikan.
