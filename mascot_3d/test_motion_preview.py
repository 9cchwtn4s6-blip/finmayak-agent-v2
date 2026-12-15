import bpy,sys,os,time
from pathlib import Path
p = Path(__file__).parent
sys.path.insert(0,str(p))
from render_mascot_interactions import *
scene = bpy.context.scene
rig=bpy.data.objects["Mascot_Rig"]
setup_render(scene)
scene.eevee.taa_render_samples = 5
scene.render.resolution_x = scene.render.resolution_y = 384
a=new_action(rig, "test")
pose(rig,1)
pose(rig,15,l=((-.18,-.21,.43), (-22,-57,0), "present"),r=((.1,-.12,.38), (24,-34,29),"present"),blink=.7)
smooth(a)
print('Setup complete',flush=True)
render(scene,[1,7,10,15],p/'screen_test')
