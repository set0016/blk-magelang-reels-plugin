# Katalog Transisi Editorial Bervariasi (`FFmpeg xfade`, `v1.10.0`)

**DILARANG mengulang 4 transisi yang sama** (`slideleft`, `slideright`, `wipeleft`, `wiperight`) sepanjang video. Gunakan `"transition": "auto"` agar **Smart Editorial Transition Choreographer** di `render_reels.py` memilih otomatis dari **31 transisi terkurasi** (tanpa pengulangan *family* berurutan), atau pilih eksplisit dari tabel berikut:

## Kategori & Koreografi Transisi Terkurasi

| Kategori | Pilihan `xfade` | Durasi @ `60 fps` | Cocok Untuk |
| :--- | :--- | :--- | :--- |
| **Soft Feather Wipes** | `smoothleft`, `smoothright`, `smoothup`, `smoothdown` | `13 frame` (`0.2167s`) | Alur VO modern & halus |
| **Card Cover & Reveal** | `coverleft`, `coverright`, `coverup`, `coverdown`, `revealleft`, `revealright`, `revealup`, `revealdown` | `11 frame` (`0.1833s`) | Pergantian kartu/foto & kolase |
| **Blur & Zoom** | `hblur`, `zoomin` | `11 frame` (`0.1833s`) | Masuk *highlight* & *music_break* |
| **Directional Wind & Diagonal** | `hlwind`, `hrwind`, `vuwind`, `vdwind`, `diagtl`, `diagtr`, `diagbl`, `diagbr` | `11–13 frame` (`0.1833s – 0.2167s`) | Aksi cepat & pergantian energi |
| **Editorial Breath / Dip** | `fadewhite`, `fadeblack`, `fadefast` | `9–15 frame` (`0.15s – 0.25s`) | Pembuka *break* / ganti segmen / masuk CTA |
| **Cinema Shutter Open** | `vertopen`, `horzopen` | `13 frame` (`0.2167s`) | Pergantian bab & kejuruan baru |
| **Classic Slides** | `slideleft`, `slideright`, `slideup`, `slidedown` | `10–12 frame` (`0.17s – 0.20s`) | Selingan ritme (maks jarang) |
| **Hard Cut / Auto** | `"cut"` (`concat`, tanpa overlap), `"auto"` (otomatis beragam) | `0 frame` / otomatis | Potongan tajam atau mode default |

> **Anti-Monotoni Otomatis:** Jika `timeline.json` berisi `>= 6` klip dan hanya memakai `slideleft/slideright/wipeleft/wiperight`, `render_reels.py` otomatis mendiversifikasi seluruh transisi ke pool editorial di `resources/brand.json` (gunakan `--strict-transitions` hanya bila ingin memaksa persis seperti tertulis).
> **Hindari:** `dissolve` lambat (`> 0.30s`), `pixelize`, atau `circlecrop` jadul untuk video dokumentasi resmi.

## Aturan Teknis `xfade` Tanpa Drift Frame (60 fps Final / 30 fps Draft)
Misalkan $F \in \{60, 30\}$ adalah frame rate target:
1. Setiap klip ke-`i` harus dirender dengan **durasi bruto = durasi tampil + overlap transisi keluar** (`trans_dur`), dengan spesifikasi identik (`1080×1920`, `fps=F`, `settb=1/F`, `yuv420p`, `setsar=1`).
2. `trans_dur` dibulatkan ke kelipatan frame eksak:
   $$d_i = \frac{\text{round}(t_d \cdot F)}{F}$$
   Contoh di `60 fps`: `11 frame` → $d_i = 11/60 \approx 0.1833\text{s}$; `13 frame` → $0.2167\text{s}$; `15 frame` → $0.25\text{s}$; `"cut"` → $0.0\text{s}$ (`concat=n=2:v=1:a=0`).
3. Rumus offset tepat untuk rantai `xfade` ke-`i` (antara output kumulatif dan klip ke-`i+1`):
   $$\text{offset}_i = \sum_{k=0}^{i} L_k - \sum_{k=0}^{i} d_k$$
   di mana $L_k$ adalah durasi bruto klip ke-$k$ dan $d_k$ adalah durasi transisi keluar dari klip ke-$k$.
4. Total durasi akhir video:
   $$T_{\text{total}} = \sum_{k=0}^{N-1} L_k - \sum_{k=0}^{N-2} d_k$$
   Selalu pastikan $T_{\text{total}}$ tepat sama dengan durasi `final_audio.mp3`!
5. Untuk ekspor `1080×1920 @ 60 fps`, gunakan **H.264 High Level `4.2`** (`-profile:v high -level 4.2`).
