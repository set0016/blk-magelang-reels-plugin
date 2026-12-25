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

## 2. Canvas & Instagram Reels Safe Zone (`1080 × 1920`)

Seluruh teks utama, angka tanggal, kartu, dan tombol CTA **WAJIB** berada di dalam *Safe Box* agar tidak bertabrakan dengan UI Reels maupun area tempel aset manual di Canva:

- **Top Safe Zone (`0px – 288px` / `15%` Atas):** **KOSONG BERSIH.** Dilarang merender logo instansi, teks judul, atau elemen penting (untuk UI atas Reels & tempel logo vektor manual di Canva).
- **Bottom Safe Zone (`1500px – 1920px` / `22%` Bawah):** **KOSONG BERSIH.** Dilarang merender teks penting, angka, atau badge/footer medsos secara default (untuk caption/username Reels & tempel badge medsos manual di Canva).
- **Right UI Margin (`x > 940px`, khusus area `y > 960px`):** Hindari meletakkan ujung teks penting atau tombol mepet kanan agar tidak tertimpa ikon Like/Comment/Share/Save Instagram.
- **Active Content Safe Box:**
  - `top: 288px`
  - `bottom: 420px` (tinggi bersih konten: `1212px`)
  - `paddingLeft: 80px`, `paddingRight: 110px` (atau centered `maxWidth: 840px`)
- **Toggle Wajib di Schema:**
  - `showSafeZoneGuides: boolean` (default `true` saat preview, wajib `false` saat render final).
  - `showFooterContact: boolean` (default `false`; jika `true`, tampilkan `@blkmagelang • WA 08987143888` tepat di atas garis `bottom: 420px`, bukan di tepi bawah layar).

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
- **Sinkronisasi Beat (`useBeat`):** Elemen lingkaran halo, badge urgensi, dan tombol CTA berdenyut tipis (`scale 1.0 → 1.05`, rotasi `±1.5deg`) mengikuti BPM musik.
- **Tipografi Kinetik (`useVoice`):** Kata muncul atau berganti warna ke `#FACC15` (di latar gelap) / `#FF6B35` (di latar terang) tepat saat diucapkan di VO (`timestamps.json`).
- **Transisi Antar Scene:** Cepat dan tegas (`10–12 frame` di `60 fps`) memakai `slide` atau `wipe` — jangan pakai crossfade lambat.
- **Komposisi Objek / Cutout:**
  - Gunakan cutout PNG transparan atau ilustrasi vektor bersih di depan *shape/arch* kontras (khusus **Mode Motion Graphics** yang memakai 3-zone radial gradient penuh).
  - Untuk **Mode Dokumentasi Kegiatan (`v1.3.0`):**
    - **Tanpa Overlay Biru/Putih Transparan (`edge_scrim: false`):** Jangan menutupi video asli dengan *wash*/gradasi biru atau putih transparan. Hanya tampilkan *pill*, *headline chip*, *caption chip*, dan *CTA card* bersih di atas video.
    - **Color Grading Sinematik Konsisten Multi-Kamera:** Seluruh klip (VO maupun `music_break`) wajib melewati *auto-normalisasi exposure & white balance per kamera* (berbasis `signalstats` `YAVG`/`UAVG`/`VAVG` + konversi HDR/BT.2020 → `bt709`) lalu satu *film look* sinematik identik (`curves` S-curve + *split-tone* teal-shadow / warm-highlight + `contrast 1.06`, `saturation 1.08`, `unsharp`, `vignette` halus) agar video dari HP/kamera berbeda terasa satu kesatuan.
    - **Backdrop Chip Ringkas di Belakang Setiap Tulisan:** Headline (maks 2 baris) dibungkus *rounded dark frosted chip* rapat (`#0F172A @ 84%`, border `rgba(255,255,255,0.19)`, soft shadow, aksen bar vertikal kiri `7px` kuning `#FACC15` / coral `#FF6B35`) dengan teks Baris 1 `#FFFFFF` & Baris 2 `#FACC15`. Eyebrow pill memakai soft shadow & border tipis; footer opsional juga memakai pill gelap ringkas.
    - **Desain Caption Seragam dari `0:00` hingga Akhir:** Seluruh blok VO menggunakan **satu desain caption konsisten** (tidak berubah-ubah antar scene): *rounded dark chip* rapat (`#0F172A @ 85%`, border `rgba(255,255,255,0.19)`, radius `22px`), font `Plus Jakarta Sans ExtraBold` (`44px`), teks `#FFFFFF` dengan kata aktif tersinkronisasi **`#FACC15`**. Saat `music_break`, caption otomatis disembunyikan.
