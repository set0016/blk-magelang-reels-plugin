# Katalog Variasi Transisi CapCut (`FFmpeg xfade`)

Daftar transisi `xfade` terkurasi di FFmpeg 6.1+ yang terlihat modern, mulus, dan mirip template viral CapCut (menghindari efek norak seperti `pixelize`).

## Koreografi yang Direkomendasikan per Suasana Adegan

| Momen / Jenis Perpindahan | Transisi `xfade` Pilihan | Durasi Ideal | Efek Visual |
| :--- | :--- | :--- | :--- |
| **Masuk Jeda Musik / Beat Drop / Percikan Api** | `fadewhite` | `0.20s – 0.26s` | Kilatan flash putih-hangat (*CapCut White Flash*) |
| **Pindah Angle Cepat (Aksi Bengkel / Gerinda)** | `hblur`, `hlwind`, `hrwind` | `0.24s – 0.30s` | Efek *whip-pan speed blur* yang dinamis |
| **Pindah Tahapan Materi (Disiplin → APD → Fabrikasi)** | `slideleft`, `slideright`, `wipeleft`, `wiperight` | `0.28s – 0.35s` | Geseran tegas dan bersih ala template Reels modern |
| **Highlight Klimaks (4K Welding / Reveal Utama)** | `zoomin`, `circleopen`, `radial` | `0.28s – 0.34s` | Efek *punch zoom-through* ke subjek utama |
| **Alur Narasi Tenang (Evaluasi / Diskusi / Penutup)** | `smoothleft`, `smoothright`, `smoothup`, `dissolve` | `0.34s – 0.42s` | Transisi halus dan elegan ala dokumenter Humas |

## Aturan Teknis `xfade` Tanpa Drift Frame
1. Setiap klip ke-`i` harus dirender dengan **durasi bruto = durasi tampil + overlap transisi keluar** (`trans_dur`), dengan spesifikasi identik (`1080×1920`, `fps=30`, `settb=1/30`, `yuv420p`, `setsar=1`).
2. Rumus offset tepat untuk rantai `xfade` ke-`i` (antara output kumulatif dan klip ke-`i+1`):
   $$\text{offset}_i = \sum_{k=0}^{i} L_k - \sum_{k=0}^{i} d_k$$
   di mana $L_k$ adalah durasi bruto klip ke-$k$ dan $d_k$ adalah durasi transisi keluar dari klip ke-$k$.
3. Total durasi akhir video:
   $$T_{\text{total}} = \sum_{k=0}^{N-1} L_k - \sum_{k=0}^{N-2} d_k$$
   Selalu pastikan $T_{\text{total}}$ tepat sama dengan durasi `final_audio.mp3`!
