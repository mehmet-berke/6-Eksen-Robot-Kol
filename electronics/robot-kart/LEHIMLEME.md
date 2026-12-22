# Elle lehimleme – Robot Kart v0.3

Bütün parçalar normal havyayla lehimlenir, sıcak hava gerekmez. 57 SMD parça var, en küçüğü 0805 (2 × 1,25 mm). Parça değerleri: [MALZEME.md](MALZEME.md). Yerler ve yönler: `robot-kart-ust.png`, `robot-kart-sema.pdf`.

## Gerekenler

- Isı ayarlı havya (yaklaşık 60 W), 1,5-2 mm düz uç ve kalın parçalar için daha büyük uç
- 0,5-0,8 mm Sn60/Pb40 veya Sn63/Pb37 lehim teli
- Flux, lehim emici fitil, ince cımbız, multimetre

## Sıra

1. **0805 direnç, kondansatör, LED ve zener** (320-340 °C): bir pede az lehim koy, parçayı cımbızla tutup o ucu erit, sonra diğer ucu lehimle.
2. **TVS diyotlar:** D2, D4, D6, D9
3. **1N5817, header'lar, JST'ler, PTC**
4. **Sigorta yuvaları, klemensler, IRF4905** (370-380 °C, büyük uç): kalın bakır ısıyı çeker.
5. **Elektrolitik kondansatörler**

ESP32 ve TMC2209 soketlerini modül takılıyken hizala, birer pinini lehimle, modülü çıkarıp kalanını tamamla.

JP2-JP4 lehim köprüleri açık kalır. Yalnız TMC2209 modülünde UART diğer PDN pinindeyse kapatılır.

## Yönü önemli olanlar

| Parça | İşaret |
|---|---|
| LED, zener, TVS, 1N5817 | Çizgi veya işaret katot |
| Elektrolitik kondansatör | Çizgili taraf eksi; ters takılırsa patlayabilir |
| IRF4905 | Karttaki kılıf çizimine göre |

100 nF ve 10 µF 0805 kondansatörlerin üstünde yazı yoktur; karıştırma.

## İlk enerji

1. ESP32, TMC2209'lar ve servolar takılı olmasın; JP1 ve F3 çıkık olsun.
2. Multimetreyle 24 V, 5 V ve 3,3 V hatlarının GND ile kısa devre olmadığını ölç.
3. 24 V ver, LM2596'yı 5,0 V'a, XL4016'yı 5,0-5,5 V'a ayarla.
4. Enerjiyi kes, F3 ve JP1'i tak, enerji verip gerilimleri ölç.
5. Enerjiyi kes, modülleri tak.

USB takılıyken JP1 çıkık olmalı. Enerji varken step motor kablosu söküp takma. Firmware'e TMC2209 UART kodu eklenmeden mikroadım ayarı yanlış olur.

Kurşunlu lehimde ortamı havalandır, bitince ellerini yıka.
