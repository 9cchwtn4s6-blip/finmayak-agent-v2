# Жесты Мистера Фонда

Все команды выполняются из корня проекта. Требуются Blender 4.2, ffmpeg с libvpx, Python с Pillow.

```powershell
& "C:\Program Files\Blender Foundation\Blender 4.2\blender.exe" -b mascot_3d/finmayak_mascot.blend -t 3 --python-exit-code 1 -P mascot_3d/render_reactions.py
.\.venv\Scripts\python.exe -X utf8 mascot_3d/export_reactions.py
.\.venv\Scripts\python.exe -X utf8 mascot_3d/review_reactions.py
```

Первая команда использует исходную камеру и риг, пишет 94 опорных кадра в reactions, пропускает существующие. При изменении ключей задайте scene.render.use_overwrite=True в render_reactions.py. Вторая команда кодирует шесть клипов с симметричным возвратом в исходную позу в static/mr-fund. У всех клипов одинаковый холст и положение камеры. Последняя команда проверяет восемь роликов с учётом погрешности прозрачности VP9 и сохраняет reactions/contact.png.

Для tap и tablet применяются исходные мастера render_mascot_interactions.py с частотой 30 кадров/с и размером 560 пикселей. Запустите contact_cues.py с двумя путями к каталогам мастеров, сначала для касания (включая glass.wav), затем для планшета. Оба пути могут указывать на один каталог при полных исходниках. Полученные reactions/tap-v2.webm и reactions/tablet-v2.webm после просмотра копируются в static/mr-fund без суффикса -v2. Исходные версии сохранены в reactions/tap-original.webm и reactions/tablet-original.webm.
## Два жеста для диалога

Кадры 95–110 — inspect, взгляд вниз и жест при выборе показателя или периода на развёрнутом экране. Кадры 111–128 — reflect, пауза при сомнении. Исходная камера и риг сохранены. Для повторного рендера только второго жеста добавьте аргументы -- --reflect к команде Blender. Экспорт новых жестов в оба формата и проверка прозрачности выполняются отдельно.

~~~powershell
.\.venv\Scripts\python.exe -X utf8 mascot_3d/export_reactions.py inspect reflect
.\.venv\Scripts\python.exe -X utf8 mascot_3d/review_reactions.py
~~~

Проверочный лист с десятью жестами находится в reactions/contact-sprint.png. Старая запись mr-fund-motions.mp4 не включает эти два движения.
