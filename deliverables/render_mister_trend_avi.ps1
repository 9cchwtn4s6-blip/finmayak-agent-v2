$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
[StructLayout(LayoutKind.Sequential, CharSet=CharSet.Ansi, Pack=4)] public struct AVISTREAMINFO {
 public UInt32 fccType,fccHandler,dwFlags,dwCaps; public UInt16 wPriority,wLanguage; public UInt32 dwScale,dwRate,dwStart,dwLength,dwInitialFrames,dwSuggestedBufferSize,dwQuality,dwSampleSize; public Int32 left,top,right,bottom; public UInt32 dwEditCount,dwFormatChangeCount; [MarshalAs(UnmanagedType.ByValTStr,SizeConst=64)] public string szName;
}
public static class AviNative {
 [DllImport("avifil32.dll")] public static extern void AVIFileInit();
 [DllImport("avifil32.dll", CharSet=CharSet.Unicode)] public static extern int AVIFileOpenW(out IntPtr ppFile,string szFile,UInt32 mode,IntPtr clsid);
 [DllImport("avifil32.dll")] public static extern int AVIFileCreateStreamW(IntPtr pFile,out IntPtr ppStream,ref AVISTREAMINFO psi);
 [DllImport("avifil32.dll")] public static extern int AVIStreamSetFormat(IntPtr pStream,int lPos,IntPtr lpFormat,int cbFormat);
 [DllImport("avifil32.dll")] public static extern int AVIStreamWrite(IntPtr pStream,int lStart,int lSamples,IntPtr lpBuffer,int cbBuffer,int dwFlags,IntPtr plSampWritten,IntPtr plBytesWritten);
 [DllImport("avifil32.dll")] public static extern int AVIStreamRelease(IntPtr pStream);
 [DllImport("avifil32.dll")] public static extern int AVIFileRelease(IntPtr pFile);
}
'@
$dir='C:\Users\Анна\Documents\ChatGPT\финмаяк\deliverables'; $out=Join-Path $dir 'Мистер-Тренд-FinMayak-20сек.avi'; $png=Join-Path $dir 'mr-fund-preview.png'; $wav=Join-Path $dir 'mister-trend-bed.wav'
$W=640;$H=360;$fps=15;$frames=300
$img=[Drawing.Image]::FromFile($png); $ms=[IO.MemoryStream]::new(); $writer=[IO.BinaryWriter]::new($ms)
$fc=[Drawing.Imaging.ImageCodecInfo]::GetImageEncoders()|Where-Object MimeType -eq 'image/jpeg'|Select-Object -First 1
$ep=[Drawing.Imaging.EncoderParameters]::new(1);$ep.Param[0]=[Drawing.Imaging.EncoderParameter]::new([Drawing.Imaging.Encoder]::Quality,[long]78)
$infos=@(
 @{t='Выбираете фонд для своей цели?';s='Мистер Тренд помогает разобраться на ФинМаяке';r=@('Накопить к нужной дате','Создать финансовый запас','Увеличить капитал')},
 @{t='Начните с того, что важно вам';s='Выберите цель — агент задаст короткие вопросы';r=@('Срок инвестирования','Стартовая сумма','Готовность к колебаниям')},
 @{t='Ответьте на 7 вопросов';s='Без сложных терминов и долгих поисков';r=@('Когда понадобятся деньги?','Какую сумму планируете вложить?','Какой риск вам комфортен?')},
 @{t='Сравните подходящие фонды';s='Понятные параметры показывают различия';r=@('Расходы фонда','Просадки цены пая','Рейтинг и управляющая компания')},
 @{t='Решение — за вами, с ясной картиной';s='Один фонд или несколько: сравните варианты';r=@('Варианты под вашу цель','Объяснения простыми словами','Финальное решение — за вами')}
)
try {
 for($f=0;$f -lt $frames;$f++){
  $sec=$f/$fps;$scene=[Math]::Min(4,[int]($sec/4));$u=$sec%4
  $bmp=[Drawing.Bitmap]::new($W,$H);$g=[Drawing.Graphics]::FromImage($bmp);$g.SmoothingMode='AntiAlias';$g.TextRenderingHint='AntiAliasGridFit';$g.Clear([Drawing.Color]::FromArgb(242,240,236))
  $white=[Drawing.Brushes]::White;$ink=[Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(36,33,31));$mut=[Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(116,109,104));$red=[Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(213,43,32));$pale=[Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(246,243,239));$mint=[Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(232,245,238));$pen=[Drawing.Pen]::new([Drawing.Color]::FromArgb(229,222,216),1)
  $g.FillRectangle($red,34,23,21,17);$g.DrawString('ФИНМАЯК',[Drawing.Font]::new('Arial',12,[Drawing.FontStyle]::Bold),$ink,60,22);$g.DrawString('finmayak.com',[Drawing.Font]::new('Arial',9),$mut,533,26)
  $g.FillRectangle($white,28,58,584,275);$g.DrawRectangle($pen,28,58,584,275);$g.DrawString($infos[$scene].t,[Drawing.Font]::new('Arial',19,[Drawing.FontStyle]::Bold),$ink,48,76);$g.DrawString($infos[$scene].s,[Drawing.Font]::new('Arial',10),$mut,49,108)
  $g.FillRectangle($pale,48,144,365,149);$g.DrawString('МИСТЕР ТРЕНД  ·  ПОМОЩНИК ПО ФОНДАМ',[Drawing.Font]::new('Arial',8,[Drawing.FontStyle]::Bold),$red,63,155)
  for($ri=0;$ri -lt 3;$ri++){ $yy=181+$ri*35;$g.FillRectangle($white,60,$yy,341,28);$g.DrawRectangle($pen,60,$yy,341,28);$g.DrawString($infos[$scene].r[$ri],[Drawing.Font]::new('Arial',9),$ink,72,$yy+7);$g.DrawString(($scene -eq 3?'✓':'›'),[Drawing.Font]::new('Arial',12,[Drawing.FontStyle]::Bold),$red,382,$yy+4) }
  $g.FillRectangle($mint,432,140,150,153);$src=[Drawing.Rectangle]::new(90,100,600,610);$dst=[Drawing.Rectangle]::new(443,143,127,146);$g.DrawImage($img,$dst,$src,[Drawing.GraphicsUnit]::Pixel);$g.FillRectangle($white,452,265,111,22);$g.DrawString('Разбираемся вместе',[Drawing.Font]::new('Arial',8),$ink,461,271)
  # moving cursor and click ring
  $cx=85+(($scene*83)+[Math]::Sin($u*3)*14);$cy=205+(($scene%3)*35);$g.FillPolygon([Drawing.Brushes]::Black,@([Drawing.Point]::new($cx,$cy),[Drawing.Point]::new($cx+2,$cy+13),[Drawing.Point]::new($cx+6,$cy+9),[Drawing.Point]::new($cx+10,$cy+18),[Drawing.Point]::new($cx+13,$cy+16),[Drawing.Point]::new($cx+9,$cy+8),[Drawing.Point]::new($cx+15,$cy+8)))
  if($u -lt 0.7){$ring=[Drawing.Pen]::new([Drawing.Color]::FromArgb([int](200*(1-$u/.7)),213,43,32),2);$rad=[single](22*(1-$u/.7));$g.DrawEllipse($ring,[single]($cx+5-$rad),[single]($cy+5-$rad),[single]($rad*2),[single]($rad*2));$ring.Dispose()}
  $g.FillRectangle([Drawing.SolidBrush]::new([Drawing.Color]::FromArgb(233,229,225)),49,309,542,3);$g.FillRectangle($red,49,309,[single](542*($f/$frames)),3);$g.DrawString('Мистер Тренд не гарантирует доход. Не является инвестиционной рекомендацией.',[Drawing.Font]::new('Arial',7),$mut,48,317);$g.DrawString('Подбор  •  сравнение  •  понятные решения',[Drawing.Font]::new('Arial',8),$mut,350,340)
  $frame=[IO.MemoryStream]::new();$bmp.Save($frame,$fc,$ep);$bytes=$frame.ToArray();$ptr=[Runtime.InteropServices.Marshal]::AllocHGlobal($bytes.Length);[Runtime.InteropServices.Marshal]::Copy($bytes,0,$ptr,$bytes.Length);$writer.Write([int]$bytes.Length);$writer.Write($bytes);[Runtime.InteropServices.Marshal]::FreeHGlobal($ptr);$frame.Dispose();$g.Dispose();$bmp.Dispose();$ink.Dispose();$mut.Dispose();$red.Dispose();$pale.Dispose();$mint.Dispose();$pen.Dispose()
 }
 $writer.Dispose();$jpg=$ms.ToArray();$ms.Dispose();$img.Dispose();$reader=[IO.BinaryReader]::new([IO.File]::OpenRead($wav));$reader.ReadBytes(44)|Out-Null;$audio=$reader.ReadBytes([int]($reader.BaseStream.Length-44));$reader.Dispose()
 [AviNative]::AVIFileInit();$file=[IntPtr]::Zero;$hr=[AviNative]::AVIFileOpenW([ref]$file,$out,0x1001,[IntPtr]::Zero);if($hr -ne 0){throw "AVI open failed $hr"}
 try {
  $si=[AVISTREAMINFO]::new();$si.fccType=0x73646976;$si.fccHandler=0x47504A4D;$si.dwScale=1;$si.dwRate=$fps;$si.dwLength=$frames;$si.dwSuggestedBufferSize=50000;$si.dwQuality=7500;$si.right=$W;$si.bottom=$H;$si.szName='FinMayak video'
  $vs=[IntPtr]::Zero;$hr=[AviNative]::AVIFileCreateStreamW($file,[ref]$vs,[ref]$si);if($hr -ne 0){throw "video stream $hr"}
  $fmt=[Runtime.InteropServices.Marshal]::AllocHGlobal(40);$bih=[byte[]]::new(40);[BitConverter]::GetBytes([int]40).CopyTo($bih,0);[BitConverter]::GetBytes([int]$W).CopyTo($bih,4);[BitConverter]::GetBytes([int]$H).CopyTo($bih,8);[BitConverter]::GetBytes([UInt16]1).CopyTo($bih,12);[BitConverter]::GetBytes([UInt16]24).CopyTo($bih,14);[BitConverter]::GetBytes([UInt32]0x47504A4D).CopyTo($bih,16);[BitConverter]::GetBytes([int]0).CopyTo($bih,20);[Runtime.InteropServices.Marshal]::Copy($bih,0,$fmt,40);$hr=[AviNative]::AVIStreamSetFormat($vs,0,$fmt,40);[Runtime.InteropServices.Marshal]::FreeHGlobal($fmt);if($hr -ne 0){throw "video format $hr"}
  $off=0;for($i=0;$i -lt $frames;$i++){ $n=[BitConverter]::ToInt32($jpg,$off);$off+=4;$ptr=[Runtime.InteropServices.Marshal]::AllocHGlobal($n);[Runtime.InteropServices.Marshal]::Copy($jpg,$off,$ptr,$n);$hr=[AviNative]::AVIStreamWrite($vs,$i,1,$ptr,$n,0x10,[IntPtr]::Zero,[IntPtr]::Zero);[Runtime.InteropServices.Marshal]::FreeHGlobal($ptr);if($hr -ne 0){throw "frame $i write $hr"};$off+=$n }
  $ai=[AVISTREAMINFO]::new();$ai.fccType=0x73647561;$ai.dwScale=2;$ai.dwRate=88200;$ai.dwLength=$audio.Length/2;$ai.dwSampleSize=2;$ai.dwSuggestedBufferSize=88200;$ai.szName='Music and sound effects';$as=[IntPtr]::Zero;$hr=[AviNative]::AVIFileCreateStreamW($file,[ref]$as,[ref]$ai);if($hr -ne 0){throw "audio stream $hr"}
  $wf=[byte[]]::new(18);[BitConverter]::GetBytes([UInt16]1).CopyTo($wf,0);[BitConverter]::GetBytes([UInt16]1).CopyTo($wf,2);[BitConverter]::GetBytes([int]44100).CopyTo($wf,4);[BitConverter]::GetBytes([int]88200).CopyTo($wf,8);[BitConverter]::GetBytes([UInt16]2).CopyTo($wf,12);[BitConverter]::GetBytes([UInt16]16).CopyTo($wf,14);[BitConverter]::GetBytes([UInt16]0).CopyTo($wf,16);$wfp=[Runtime.InteropServices.Marshal]::AllocHGlobal(18);[Runtime.InteropServices.Marshal]::Copy($wf,0,$wfp,18);$hr=[AviNative]::AVIStreamSetFormat($as,0,$wfp,18);[Runtime.InteropServices.Marshal]::FreeHGlobal($wfp);if($hr -ne 0){throw "audio format $hr"}
  $ap=[Runtime.InteropServices.Marshal]::AllocHGlobal($audio.Length);[Runtime.InteropServices.Marshal]::Copy($audio,0,$ap,$audio.Length);$hr=[AviNative]::AVIStreamWrite($as,0,$audio.Length/2,$ap,$audio.Length,0,[IntPtr]::Zero,[IntPtr]::Zero);[Runtime.InteropServices.Marshal]::FreeHGlobal($ap);if($hr -ne 0){throw "audio write $hr"};[AviNative]::AVIStreamRelease($as)|Out-Null;[AviNative]::AVIStreamRelease($vs)|Out-Null
 } finally {[AviNative]::AVIFileRelease($file)|Out-Null}
 Get-Item $out|Select-Object FullName,Length
} catch {throw} finally {if($img){$img.Dispose()};if($writer){$writer.Dispose()};if($ms){$ms.Dispose()}}
