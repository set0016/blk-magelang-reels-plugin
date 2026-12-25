# Katalog Transisi Cepat Reels Factory (`FFmpeg xfade`)

Sesuai **BLK Magelang — Reels Design System (9:16 Portrait)**, transisi antar scene wajib **cepat dan tegas (`10–12 frame` di `60 fps`, yaitu `0.17s–0.20s`)** menggunakan `slide` atau `wipe` — **hindari crossfade lambat**.

## Koreografi Transisi Utama (Default)

| Momen / Jenis Perpindahan | Transisi `xfade` Pilihan | Durasi @ `60 fps` | Durasi @ `30 fps` (Draft) |
| :--- | :--- | :--- | :--- |
| **Ganti Tema Gelap (`Electric Cobalt`) ↔ Terang (`Cloud Mist`)** | `slideleft`, `slideright` | `10–12 frame` (`0.17s – 0.20s`) | `5–6 frame` (`0.17s – 0.20s`) |
| **Pindah Tahapan Materi / Kejuruan** | `wipeleft`, `wiperight` | `10–12 frame` (`0.17s – 0.20s`) | `5–6 frame` (`0.17s – 0.20s`) |
| **Masuk Highlight / Jeda Musik (`music_break`)** | `slideup`, `slidedown` (atau `slideleft`) | `10–12 frame` (`0.17s – 0.20s`) | `5–6 frame` (`0.17s – 0.20s`) |
| **Aksi Cepat / Percikan Api (Opsional Tambahan)** | `hlwind`, `hrwind`, `hblur` | `10–12 frame` (`0.17s – 0.20s`) | `5–6 frame` (`0.17s – 0.20s`) |

> **Hindari:** `dissolve` atau `fade` lambat (`> 0.25s`) antar scene utama karena melemahkan ritme *pattern interrupt*.

## Aturan Teknis `xfade` Tanpa Drift Frame (60 fps Final / 30 fps Draft)
Misalkan $F \in \{60, 30\}$ adalah frame rate target:
1. Setiap klip ke-`i` harus dirender dengan **durasi bruto = durasi tampil + overlap transisi keluar** (`trans_dur`), dengan spesifikasi identik (`1080×1920`, `fps=F`, `settb=1/F`, `yuv420p`, `setsar=1`).
2. `trans_dur` dibulatkan ke kelipatan frame eksak:
   $$d_i = \frac{\text{round}(t_d \cdot F)}{F}$$
   Contoh di `60 fps`: `11 frame` → $d_i = 11/60 \approx 0.1833\text{s}$.
3. Rumus offset tepat untuk rantai `xfade` ke-`i` (antara output kumulatif dan klip ke-`i+1`):
   $$\text{offset}_i = \sum_{k=0}^{i} L_k - \sum_{k=0}^{i} d_k$$
   di mana $L_k$ adalah durasi bruto klip ke-$k$ dan $d_k$ adalah durasi transisi keluar dari klip ke-$k$.
4. Total durasi akhir video:
   $$T_{\text{total}} = \sum_{k=0}^{N-1} L_k - \sum_{k=0}^{N-2} d_k$$
   Selalu pastikan $T_{\text{total}}$ tepat sama dengan durasi `final_audio.mp3`!
5. Untuk ekspor `1080×1920 @ 60 fps`, gunakan **H.264 High Level `4.2`** (`-profile:v high -level 4.2`).
