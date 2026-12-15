$ErrorActionPreference = 'Stop'
$root = 'C:\Users\Анна\Documents\ChatGPT\финмаяк'
$out = Join-Path $root 'deliverables'
$audioPath = Join-Path $out 'mister-trend-bed.wav'
$videoPath = Join-Path $out 'Мистер-Тренд-FinMayak-20сек.mp4'
$sourcePng = Join-Path $out 'mr-fund-preview.png'

# Generate a gentle original synth bed with soft cursor-like chimes.
$rate = 44100; $seconds = 20; $samples = $rate * $seconds
$stream = [IO.File]::Create($audioPath)
$writer = [IO.BinaryWriter]::new($stream)
$writer.Write([Text.Encoding]::ASCII.GetBytes('RIFF')); $writer.Write([int](36 + $samples * 2)); $writer.Write([Text.Encoding]::ASCII.GetBytes('WAVE'))
$writer.Write([Text.Encoding]::ASCII.GetBytes('fmt ')); $writer.Write([int]16); $writer.Write([int16]1); $writer.Write([int16]1); $writer.Write([int]$rate); $writer.Write([int]($rate*2)); $writer.Write([int16]2); $writer.Write([int16]16)
$writer.Write([Text.Encoding]::ASCII.GetBytes('data')); $writer.Write([int]($samples*2))
$notes = @(261.63,329.63,392.00,329.63,293.66,349.23,440.00,349.23,246.94,311.13,369.99,311.13,261.63,329.63,392.00,493.88,392.00,329.63,293.66,349.23)
for ($i=0; $i -lt $samples; $i++) {
  $t = $i / $rate; $n = [int][Math]::Floor($t)
  $env = [Math]::Min(1,$t*5) * [Math]::Min(1,($seconds-$t)*4)
  $tone = [Math]::Sin(2*[Math]::PI*$notes[$n]*$t) + 0.42*[Math]::Sin(2*[Math]::PI*$notes[$n]*2*$t)
  $v = 0.10*$tone*$env
  foreach ($hit in @(1.1,4.2,8.1,12.3,16.2,19.0)) { $d=$t-$hit; if ($d -ge 0 -and $d -lt 0.28) { $v += 0.24*[Math]::Sin(2*[Math]::PI*(880-1100*$d)*$d)*[Math]::Exp(-15*$d) } }
  $writer.Write([int16][Math]::Max(-32767,[Math]::Min(32767,[Math]::Round($v*32767))))
}
$writer.Dispose()

$ppt = New-Object -ComObject PowerPoint.Application
$ppt.Visible = -1
$pres = $ppt.Presentations.Add()
$pres.PageSetup.SlideSize = 16 # 16:9 widescreen
$W=960; $H=540
$red = 0xD52B20; $ink = 0x24211F; $muted = 0x746D68; $mint = 0xE8F5EE; $paper = 0xF6F3EF
$slides = @(
  @{title='Выбираете фонд для своей цели?'; sub='Мистер Тренд помогает разобраться на ФинМаяке'; rows=@('Накопить к нужной дате','Создать финансовый запас','Увеличить капитал')},
  @{title='Начните с того, что важно вам'; sub='Выберите цель — агент задаст короткие вопросы'; rows=@('Срок инвестирования','Стартовая сумма','Готовность к колебаниям')},
  @{title='Ответьте на 7 вопросов'; sub='Без сложных терминов и долгих поисков'; rows=@('Когда могут понадобиться деньги?','Какую сумму планируете вложить?','Какой риск вам комфортен?')},
  @{title='Сравните подходящие фонды'; sub='Понятные параметры помогают увидеть различия'; rows=@('Расходы фонда','Просадки цены пая','Рейтинг и управляющая компания')},
  @{title='Решение — за вами, с ясной картиной'; sub='Один фонд или несколько: сравните варианты и риски'; rows=@('Подходящие варианты по вашей цели','Объяснение простыми словами','Финальное решение остаётся за вами')}
)
function AddText($slide,$text,$x,$y,$w,$h,$size,$color,$bold=$false) {
  $sh=$slide.Shapes.AddTextbox(1,$x,$y,$w,$h); $sh.TextFrame.TextRange.Text=$text; $sh.TextFrame.TextRange.Font.Name='Arial'; $sh.TextFrame.TextRange.Font.Size=$size; $sh.TextFrame.TextRange.Font.Bold=[int]$bold; $sh.TextFrame.TextRange.Font.Color.RGB=$color; $sh.TextFrame.MarginLeft=0; $sh.TextFrame.MarginRight=0; $sh.TextFrame.MarginTop=0; $sh.TextFrame.MarginBottom=0; return $sh
}
try {
 for ($si=0; $si -lt 5; $si++) {
  $s=$pres.Slides.Add($si+1,12); $s.FollowMasterBackground=0; $s.Background.Fill.Solid(); $s.Background.Fill.ForeColor.RGB=0xF2F0EC
  $logo=$s.Shapes.AddShape(1,44,31,29,24); $logo.Fill.ForeColor.RGB=$red; $logo.Line.Visible=0
  AddText $s 'ФИНМАЯК' 81 32 170 28 16 $ink $true | Out-Null; AddText $s 'finmayak.com' 803 34 120 24 13 $muted | Out-Null
  $panel=$s.Shapes.AddShape(1,42,83,876,399); $panel.Fill.ForeColor.RGB=0xFFFFFF; $panel.Line.ForeColor.RGB=0xE4DED8
  AddText $s $slides[$si].title 73 112 630 48 28 $ink $true | Out-Null; AddText $s $slides[$si].sub 75 162 640 34 15 $muted | Out-Null
  $card=$s.Shapes.AddShape(1,72,214,548,214); $card.Fill.ForeColor.RGB=$paper; $card.Line.Visible=0
  AddText $s 'МИСТЕР ТРЕНД  ·  ПОМОЩНИК ПО ФОНДАМ' 94 231 500 28 12 $red $true | Out-Null
  for($ri=0;$ri -lt 3;$ri++) { $yy=274+48*$ri; $r=$s.Shapes.AddShape(1,91,$yy,510,38); $r.Fill.ForeColor.RGB=0xFFFFFF; $r.Line.ForeColor.RGB=0xE7E0DA; AddText $s $slides[$si].rows[$ri] 108 ($yy+9) 455 22 14 $ink | Out-Null; AddText $s ($si -eq 3 ? '✓' : '›') 570 ($yy+6) 20 26 18 $red $true | Out-Null }
  $side=$s.Shapes.AddShape(1,653,206,225,225); $side.Fill.ForeColor.RGB=$mint; $side.Line.Visible=0
  $pic=$s.Shapes.AddPicture($sourcePng,0,-1,665,211,202,202)
  $pic.PictureFormat.CropLeft=0.02; $pic.PictureFormat.CropRight=0.51; $pic.PictureFormat.CropTop=0.08; $pic.PictureFormat.CropBottom=0.04
  $bubble=$s.Shapes.AddShape(1,680,408,180,44); $bubble.Fill.ForeColor.RGB=0xFFFFFF; $bubble.Line.Visible=0; AddText $s 'Разбираемся вместе' 695 420 155 23 13 $ink | Out-Null
  $line=$s.Shapes.AddShape(1,74,454,812,4); $line.Fill.ForeColor.RGB=0xE9E5E1; $line.Line.Visible=0; $prog=$s.Shapes.AddShape(1,74,454,812,4); $prog.Fill.ForeColor.RGB=$red; $prog.Line.Visible=0; $prog.Width=[double](812.0*(($si+1)/5.0))
  AddText $s 'Мистер Тренд не гарантирует доход. Не является инвестиционной рекомендацией.' 73 462 800 17 9 $muted | Out-Null
  $s.SlideShowTransition.AdvanceOnTime= -1; $s.SlideShowTransition.AdvanceTime=4; $s.SlideShowTransition.EntryEffect=0
 }
 $audio=$pres.Slides.Item(1).Shapes.AddMediaObject2($audioPath,0,-1,1,3,3)
 $audio.AnimationSettings.PlaySettings.PlayOnEntry=-1; $audio.AnimationSettings.PlaySettings.LoopUntilStopped=-1; $audio.AnimationSettings.PlaySettings.HideWhileNotPlaying=-1
 $pres.SaveAs((Join-Path $out 'Мистер-Тренд-сценарий.pptx'))
 $ppt.DisplayAlerts=0
 $ppt.GetType().InvokeMember('CreateVideo',[Reflection.BindingFlags]::InvokeMethod,$null,$ppt,[object[]]@($videoPath,$true,4,720,24,$false))
 while ($ppt.GetType().InvokeMember('CreateVideoStatus',[Reflection.BindingFlags]::GetProperty,$null,$ppt,$null) -eq 1) { Start-Sleep -Seconds 2 }
 Start-Sleep -Seconds 3
 Write-Output ("STATUS={0}; VIDEO={1}" -f $ppt.GetType().InvokeMember('CreateVideoStatus',[Reflection.BindingFlags]::GetProperty,$null,$ppt,$null),$videoPath)
} finally { if($pres){$pres.Close()}; if($ppt){$ppt.Quit()} }
