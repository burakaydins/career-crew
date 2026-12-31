# career-crew

İlana göre CV uyarlayan, ama CV'de olmayan hiçbir şeyi eklemeyen bir iş başvurusu asistanı.

[![tests](https://github.com/burakaydins/career-crew/actions/workflows/tests.yml/badge.svg)](https://github.com/burakaydins/career-crew/actions/workflows/tests.yml) ![Python](https://img.shields.io/badge/python-3.11%2B-blue) ![Lisans](https://img.shields.io/badge/lisans-MIT-green)

![career-crew demo: ilk turda eklenen uydurmalar kod kontrolünde yakalanıyor, ikinci turda CV düzeltiliyor](docs/demo.gif)

Aynı çalıştırma web arayüzünde:

![career-crew web arayüzü: ajanlar canlı çalışıyor, sonunda ilanın istekleri ve hazır CV yan yana görünüyor](docs/web-demo.gif)

CV'de olmayan beceriyi ilana uysun diye ekleyen araçlardan rahatsız olduğum için yazdım. İlanı ve CV'yi veriyorsunuz, ajanlar ilana göre düzenlenmiş bir CV, ön yazı, mülakat hazırlığı ve rapor çıkarıyor. CV'deki her madde orijinal CV'nizden bir alıntıya bağlanıyor ve bunu model değil kod kontrol ediyor. İlanda istenip sizde olmayan şey CV'ye eklenmiyor, eksik olarak yazılıyor.

## Hızlı başlangıç

Python 3.11 ya da üstü gerekiyor.

```bash
git clone https://github.com/burakaydins/career-crew.git && cd career-crew
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[api,dev]"
career-crew web
```

Açılan sayfada ilanı ve CV'yi verip başlatın. Varsayılan deneme modunda hesap gerekmiyor: hazır bir örnek oynatılıyor, dosyalarınız bir modele gönderilmiyor.

Kendi CV'nizle gerçek sonuç almak için bir model seçin. Claude aboneliğiniz varsa:

```bash
career-crew web --mod claude-code
```

Terminalden de çalışıyor:

```bash
career-crew --ilan ilan.pdf --cv cv.docx --mod claude-code --pdf --docx
```

| Mod | Ne gerekiyor |
|---|---|
| `mock` (varsayılan) | Hiçbir şey, yalnızca demo |
| `claude-code` | Claude Pro ya da Max aboneliği ve `claude auth login` |
| `api` | Anthropic API anahtarı |
| `openai`, `gemini` | İlgili API anahtarı ve `--model` |
| `ollama` | Bilgisayarınızda bir model ve `--model`; CV dışarı çıkmaz |

`api`, `openai`, `gemini` ve `ollama` modlarını gerçek bir modelle henüz denemedim.

## Neler yapabiliyor

- İlanı dosyadan, metinden ya da internet adresinden okuyor; CV `.pdf`, `.docx`, `.md`, `.txt` ya da görsel olabiliyor.
- Uydurma beceri, rakam, tarih ve unvanı kodla yakalıyor.
- Sonucu PDF ve Word olarak veriyor.
- Tüm geçmişinizi tek dosyada tutarsanız ilana uyan maddeleri seçiyor (`--master`).
- Deneme mülakatı yapıyor ve başvurularınızın listesini tutuyor.

Hepsinin kullanımı, sınırları ve nasıl çalıştığı [ayrıntılar sayfasında](docs/AYRINTILAR.md).

## Gizlilik

Program kendi bilgisayarınızda çalışıyor. CV'niz yalnızca seçtiğiniz model sağlayıcısına gidiyor, analitik yok. `runs/`, `memory/` ve `.env` repoya girmiyor.

Yapay zekâ çıktıları hatalı olabilir. Başvurmadan önce her şeyi kendiniz okuyun.

## Lisans

[MIT](LICENSE). Tasarım notları [KARIYER-EKIBI.md](KARIYER-EKIBI.md) dosyasında.
