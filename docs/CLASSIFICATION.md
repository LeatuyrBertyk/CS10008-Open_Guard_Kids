# Bảng phân loại nội dung và điểm cuối DoH {#sec-classification-table}

> Nguồn sinh dữ liệu chuẩn: `python -m shared.classification --markdown > docs/CLASSIFICATION.md`

Hệ thống phân loại sẵn 266 mục gồm 208 tên miền, 46 ứng dụng và 12 điểm cuối DNS-over-HTTPS.

Nhóm Không phù hợp lứa tuổi chỉ gồm các tên miền mô phỏng dưới hậu tố `.example` dành riêng theo chuẩn RFC 2606 và không chứa tên miền nội dung người lớn thật.

## 1. Chính sách mặc định theo độ tuổi {#sec-default-age-policies}

| Độ tuổi | Nhóm bị chặn | Ghi chú |
|---|---|---|
| 6-11 | Mạng xã hội, Không phù hợp lứa tuổi | Mạng xã hội yêu cầu $\ge 13$ tuổi theo điều khoản; trò chơi tính vào hạn mức; SafeSearch bật |
| 12-15 | Không phù hợp lứa tuổi | SafeSearch bật |
| Mọi lứa tuổi | Không chặn: Giáo dục và danh sách miễn chặn NT6 | Luôn được phép |

## 2. Danh mục 208 tên miền phân loại sẵn {#sec-classified-domains}

| # | Tên miền (gồm mọi tên miền con) | Nhóm |
|---|---|---|
| 1 | `abcya.com` | Giáo dục |
| 2 | `brainpop.com` | Giáo dục |
| 3 | `britannica.com` | Giáo dục |
| 4 | `cambridge.org` | Giáo dục |
| 5 | `classroom.google.com` | Giáo dục |
| 6 | `code.org` | Giáo dục |
| 7 | `coursera.org` | Giáo dục |
| 8 | `danang.edu.vn` | Giáo dục |
| 9 | `desmos.com` | Giáo dục |
| 10 | `dictionary.cambridge.org` | Giáo dục |
| 11 | `docs.google.com` | Giáo dục |
| 12 | `duolingo.com` | Giáo dục |
| 13 | `edx.org` | Giáo dục |
| 14 | `funbrain.com` | Giáo dục |
| 15 | `geogebra.org` | Giáo dục |
| 16 | `giaoducthoidai.vn` | Giáo dục |
| 17 | `hanoi.edu.vn` | Giáo dục |
| 18 | `harvard.edu` | Giáo dục |
| 19 | `hcm.edu.vn` | Giáo dục |
| 20 | `hcmus.edu.vn` | Giáo dục |
| 21 | `hoc247.net` | Giáo dục |
| 22 | `hocmai.vn` | Giáo dục |
| 23 | `hocthongminh.vn` | Giáo dục |
| 24 | `hoctot.nam.name.vn` | Giáo dục |
| 25 | `hust.edu.vn` | Giáo dục |
| 26 | `ixl.com` | Giáo dục |
| 27 | `k12online.vn` | Giáo dục |
| 28 | `kahoot.com` | Giáo dục |
| 29 | `khanacademy.org` | Giáo dục |
| 30 | `kids.nationalgeographic.com` | Giáo dục |
| 31 | `lms.vnedu.vn` | Giáo dục |
| 32 | `loigiaihay.com` | Giáo dục |
| 33 | `mathplayground.com` | Giáo dục |
| 34 | `merriam-webster.com` | Giáo dục |
| 35 | `mit.edu` | Giáo dục |
| 36 | `moet.gov.vn` | Giáo dục |
| 37 | `monkey.edu.vn` | Giáo dục |
| 38 | `nasa.gov` | Giáo dục |
| 39 | `nationalgeographic.com` | Giáo dục |
| 40 | `olm.vn` | Giáo dục |
| 41 | `oxfordlearnersdictionaries.com` | Giáo dục |
| 42 | `pbskids.org` | Giáo dục |
| 43 | `quizlet.com` | Giáo dục |
| 44 | `readworks.org` | Giáo dục |
| 45 | `scratch.mit.edu` | Giáo dục |
| 46 | `smas.edu.vn` | Giáo dục |
| 47 | `smithsonianmag.com` | Giáo dục |
| 48 | `stanford.edu` | Giáo dục |
| 49 | `starfall.com` | Giáo dục |
| 50 | `storylineonline.net` | Giáo dục |
| 51 | `tailieu.vn` | Giáo dục |
| 52 | `ted.com` | Giáo dục |
| 53 | `tienganh123.com` | Giáo dục |
| 54 | `vietjack.com` | Giáo dục |
| 55 | `violet.vn` | Giáo dục |
| 56 | `vndoc.com` | Giáo dục |
| 57 | `vnedu.vn` | Giáo dục |
| 58 | `vnu.edu.vn` | Giáo dục |
| 59 | `vuihoc.vn` | Giáo dục |
| 60 | `wikimedia.org` | Giáo dục |
| 61 | `wikipedia.org` | Giáo dục |
| 62 | `wiktionary.org` | Giáo dục |
| 63 | `wolframalpha.com` | Giáo dục |
| 64 | `cartoonnetwork.com` | Giải trí |
| 65 | `comic.vn` | Giải trí |
| 66 | `crunchyroll.com` | Giải trí |
| 67 | `dailymotion.com` | Giải trí |
| 68 | `dantri.com.vn` | Giải trí |
| 69 | `disney.com` | Giải trí |
| 70 | `disneyplus.com` | Giải trí |
| 71 | `fptplay.vn` | Giải trí |
| 72 | `galaxyplay.vn` | Giải trí |
| 73 | `imdb.com` | Giải trí |
| 74 | `kenh14.vn` | Giải trí |
| 75 | `kids.youtube.com` | Giải trí |
| 76 | `kimdong.com.vn` | Giải trí |
| 77 | `lego.com` | Giải trí |
| 78 | `netflix.com` | Giải trí |
| 79 | `nhaccuatui.com` | Giải trí |
| 80 | `nhandan.vn` | Giải trí |
| 81 | `nick.com` | Giải trí |
| 82 | `nickjr.com` | Giải trí |
| 83 | `pixar.com` | Giải trí |
| 84 | `soundcloud.com` | Giải trí |
| 85 | `spotify.com` | Giải trí |
| 86 | `thanhnien.vn` | Giải trí |
| 87 | `truyenqq.com.vn` | Giải trí |
| 88 | `tuoitre.vn` | Giải trí |
| 89 | `tv360.vn` | Giải trí |
| 90 | `twitch.tv` | Giải trí |
| 91 | `vieon.vn` | Giải trí |
| 92 | `vimeo.com` | Giải trí |
| 93 | `vnexpress.net` | Giải trí |
| 94 | `vtv.vn` | Giải trí |
| 95 | `vtvgo.vn` | Giải trí |
| 96 | `youtube.com` | Giải trí |
| 97 | `youtubekids.com` | Giải trí |
| 98 | `zingmp3.vn` | Giải trí |
| 99 | `bereal.com` | Mạng xã hội |
| 100 | `bigo.tv` | Mạng xã hội |
| 101 | `chat.zalo.me` | Mạng xã hội |
| 102 | `discord.com` | Mạng xã hội |
| 103 | `discord.gg` | Mạng xã hội |
| 104 | `facebook.com` | Mạng xã hội |
| 105 | `fb.com` | Mạng xã hội |
| 106 | `fbcdn.net` | Mạng xã hội |
| 107 | `instagram.com` | Mạng xã hội |
| 108 | `lemon8-app.com` | Mạng xã hội |
| 109 | `likee.video` | Mạng xã hội |
| 110 | `linkedin.com` | Mạng xã hội |
| 111 | `messenger.com` | Mạng xã hội |
| 112 | `omegle.com` | Mạng xã hội |
| 113 | `pinterest.com` | Mạng xã hội |
| 114 | `quora.com` | Mạng xã hội |
| 115 | `reddit.com` | Mạng xã hội |
| 116 | `snapchat.com` | Mạng xã hội |
| 117 | `t.me` | Mạng xã hội |
| 118 | `telegram.org` | Mạng xã hội |
| 119 | `threads.net` | Mạng xã hội |
| 120 | `tiktok.com` | Mạng xã hội |
| 121 | `tiktokcdn.com` | Mạng xã hội |
| 122 | `tiktokv.com` | Mạng xã hội |
| 123 | `tumblr.com` | Mạng xã hội |
| 124 | `twitter.com` | Mạng xã hội |
| 125 | `vk.com` | Mạng xã hội |
| 126 | `weibo.com` | Mạng xã hội |
| 127 | `x.com` | Mạng xã hội |
| 128 | `zalo.me` | Mạng xã hội |
| 129 | `battle.net` | Trò chơi |
| 130 | `blizzard.com` | Trò chơi |
| 131 | `chess.com` | Trò chơi |
| 132 | `coolmathgames.com` | Trò chơi |
| 133 | `crazygames.com` | Trò chơi |
| 134 | `ea.com` | Trò chơi |
| 135 | `epicgames.com` | Trò chơi |
| 136 | `fortnite.com` | Trò chơi |
| 137 | `freefire.garena.vn` | Trò chơi |
| 138 | `friv.com` | Trò chơi |
| 139 | `garena.com` | Trò chơi |
| 140 | `garena.vn` | Trò chơi |
| 141 | `genshin.hoyoverse.com` | Trò chơi |
| 142 | `hoyoverse.com` | Trò chơi |
| 143 | `kizi.com` | Trò chơi |
| 144 | `leagueoflegends.com` | Trò chơi |
| 145 | `lichess.org` | Trò chơi |
| 146 | `lienquan.garena.vn` | Trò chơi |
| 147 | `minecraft.net` | Trò chơi |
| 148 | `miniclip.com` | Trò chơi |
| 149 | `nintendo.com` | Trò chơi |
| 150 | `playstation.com` | Trò chơi |
| 151 | `playtogether.vn` | Trò chơi |
| 152 | `poki.com` | Trò chơi |
| 153 | `pubg.com` | Trò chơi |
| 154 | `rbxcdn.com` | Trò chơi |
| 155 | `riotgames.com` | Trò chơi |
| 156 | `roblox.com` | Trò chơi |
| 157 | `steamcommunity.com` | Trò chơi |
| 158 | `steampowered.com` | Trò chơi |
| 159 | `supercell.com` | Trò chơi |
| 160 | `vtcgame.vn` | Trò chơi |
| 161 | `xbox.com` | Trò chơi |
| 162 | `y8.com` | Trò chơi |
| 163 | `zingplay.com` | Trò chơi |
| 164 | `khongphuhop-sim-01.example` | Không phù hợp lứa tuổi |
| 165 | `khongphuhop-sim-02.example` | Không phù hợp lứa tuổi |
| 166 | `khongphuhop-sim-03.example` | Không phù hợp lứa tuổi |
| 167 | `khongphuhop-sim-04.example` | Không phù hợp lứa tuổi |
| 168 | `khongphuhop-sim-05.example` | Không phù hợp lứa tuổi |
| 169 | `khongphuhop-sim-06.example` | Không phù hợp lứa tuổi |
| 170 | `khongphuhop-sim-07.example` | Không phù hợp lứa tuổi |
| 171 | `khongphuhop-sim-08.example` | Không phù hợp lứa tuổi |
| 172 | `khongphuhop-sim-09.example` | Không phù hợp lứa tuổi |
| 173 | `khongphuhop-sim-10.example` | Không phù hợp lứa tuổi |
| 174 | `khongphuhop-sim-11.example` | Không phù hợp lứa tuổi |
| 175 | `khongphuhop-sim-12.example` | Không phù hợp lứa tuổi |
| 176 | `khongphuhop-sim-13.example` | Không phù hợp lứa tuổi |
| 177 | `khongphuhop-sim-14.example` | Không phù hợp lứa tuổi |
| 178 | `khongphuhop-sim-15.example` | Không phù hợp lứa tuổi |
| 179 | `khongphuhop-sim-16.example` | Không phù hợp lứa tuổi |
| 180 | `khongphuhop-sim-17.example` | Không phù hợp lứa tuổi |
| 181 | `khongphuhop-sim-18.example` | Không phù hợp lứa tuổi |
| 182 | `khongphuhop-sim-19.example` | Không phù hợp lứa tuổi |
| 183 | `khongphuhop-sim-20.example` | Không phù hợp lứa tuổi |
| 184 | `khongphuhop-sim-21.example` | Không phù hợp lứa tuổi |
| 185 | `khongphuhop-sim-22.example` | Không phù hợp lứa tuổi |
| 186 | `khongphuhop-sim-23.example` | Không phù hợp lứa tuổi |
| 187 | `khongphuhop-sim-24.example` | Không phù hợp lứa tuổi |
| 188 | `khongphuhop-sim-25.example` | Không phù hợp lứa tuổi |
| 189 | `khongphuhop-sim-26.example` | Không phù hợp lứa tuổi |
| 190 | `khongphuhop-sim-27.example` | Không phù hợp lứa tuổi |
| 191 | `khongphuhop-sim-28.example` | Không phù hợp lứa tuổi |
| 192 | `khongphuhop-sim-29.example` | Không phù hợp lứa tuổi |
| 193 | `khongphuhop-sim-30.example` | Không phù hợp lứa tuổi |
| 194 | `khongphuhop-sim-31.example` | Không phù hợp lứa tuổi |
| 195 | `khongphuhop-sim-32.example` | Không phù hợp lứa tuổi |
| 196 | `khongphuhop-sim-33.example` | Không phù hợp lứa tuổi |
| 197 | `khongphuhop-sim-34.example` | Không phù hợp lứa tuổi |
| 198 | `khongphuhop-sim-35.example` | Không phù hợp lứa tuổi |
| 199 | `bing.com` | Chưa phân loại |
| 200 | `example.com` | Chưa phân loại |
| 201 | `example.net` | Chưa phân loại |
| 202 | `example.org` | Chưa phân loại |
| 203 | `github.com` | Chưa phân loại |
| 204 | `google.com` | Chưa phân loại |
| 205 | `lazada.vn` | Chưa phân loại |
| 206 | `shopee.vn` | Chưa phân loại |
| 207 | `stackoverflow.com` | Chưa phân loại |
| 208 | `tiki.vn` | Chưa phân loại |

## 3. Danh mục 46 ứng dụng phân loại sẵn {#sec-classified-apps}

| # | Tiến trình | Nhóm |
|---|---|---|
| 1 | `anki.exe` | Giáo dục |
| 2 | `battle.net.exe` | Trò chơi |
| 3 | `brave.exe` | Chưa phân loại |
| 4 | `calc.exe` | Giáo dục |
| 5 | `calculatorapp.exe` | Giáo dục |
| 6 | `chrome.exe` | Chưa phân loại |
| 7 | `coccoc.exe` | Chưa phân loại |
| 8 | `code.exe` | Giáo dục |
| 9 | `discord.exe` | Mạng xã hội |
| 10 | `epicgameslauncher.exe` | Trò chơi |
| 11 | `evkey.exe` | Giáo dục |
| 12 | `excel.exe` | Giáo dục |
| 13 | `firefox.exe` | Chưa phân loại |
| 14 | `garena.exe` | Trò chơi |
| 15 | `genshinimpact.exe` | Trò chơi |
| 16 | `geogebra.exe` | Giáo dục |
| 17 | `javaw.exe` | Trò chơi |
| 18 | `leagueclient.exe` | Trò chơi |
| 19 | `messenger.exe` | Mạng xã hội |
| 20 | `minecraftlauncher.exe` | Trò chơi |
| 21 | `ms-teams.exe` | Giáo dục |
| 22 | `msedge.exe` | Chưa phân loại |
| 23 | `mspaint.exe` | Giáo dục |
| 24 | `netflix.exe` | Giải trí |
| 25 | `notepad.exe` | Giáo dục |
| 26 | `onenote.exe` | Giáo dục |
| 27 | `opera.exe` | Chưa phân loại |
| 28 | `potplayermini64.exe` | Giải trí |
| 29 | `powerpnt.exe` | Giáo dục |
| 30 | `riotclientservices.exe` | Trò chơi |
| 31 | `robloxplayerbeta.exe` | Trò chơi |
| 32 | `scratch.exe` | Giáo dục |
| 33 | `skype.exe` | Mạng xã hội |
| 34 | `spotify.exe` | Giải trí |
| 35 | `steam.exe` | Trò chơi |
| 36 | `teams.exe` | Giáo dục |
| 37 | `telegram.exe` | Mạng xã hội |
| 38 | `thonny.exe` | Giáo dục |
| 39 | `unikey.exe` | Giáo dục |
| 40 | `valorant.exe` | Trò chơi |
| 41 | `vlc.exe` | Giải trí |
| 42 | `whatsapp.exe` | Mạng xã hội |
| 43 | `winword.exe` | Giáo dục |
| 44 | `wmplayer.exe` | Giải trí |
| 45 | `zalo.exe` | Mạng xã hội |
| 46 | `zoom.exe` | Giáo dục |

## 4. Danh mục 12 điểm cuối DNS-over-HTTPS luôn chặn {#sec-blocked-doh-endpoints}

| # | Tên miền |
|---|---|
| 1 | `dns.google` |
| 2 | `dns.google.com` |
| 3 | `cloudflare-dns.com` |
| 4 | `mozilla.cloudflare-dns.com` |
| 5 | `one.one.one.one` |
| 6 | `1dot1dot1dot1.cloudflare-dns.com` |
| 7 | `dns.quad9.net` |
| 8 | `doh.opendns.com` |
| 9 | `dns.adguard.com` |
| 10 | `dns.nextdns.io` |
| 11 | `doh.cleanbrowsing.org` |
| 12 | `chrome.cloudflare-dns.com` |

Miền canary `use-application-dns.net` được trả `NXDOMAIN` để Firefox tự tắt DoH.

