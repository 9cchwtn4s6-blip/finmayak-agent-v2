"""Transparent half-cycles rendered with the hero camera on the actual Blender rig.
Run Blender 4.2 -b finmayak_mascot.blend -t 3 -P render_reactions.py
"""
import sys,time
from pathlib import Path
import bpy
p = Path(__file__).parent
sys.path.insert(0,str(p))
from render_mascot_interactions import pose,new_action,smooth,setup_render
from rig_utils import keyframe_all, set_world_loc,set_world_rot,set_face

scene = bpy.context.scene
rig=bpy.data.objects['Mascot_Rig']
setup_render(scene)
scene.eevee.taa_render_samples=6
scene.render.resolution_x=scene.render.resolution_y=384
scene.render.image_settings.compression=8
scene.render.use_persistent_data=True
scene.render.fps=16
scene.render.use_border=True
scene.render.border_min_x=.09
scene.render.border_max_x=.93
scene.render.border_min_y=.09
scene.render.border_max_y=.92
action=new_action(rig, "AgentReactions")
out=p/"reactions"
out.mkdir(exist_ok=True)
def L(x,y,z,ry=-28,rx=-38,rz=-14,hand="present"):
    return ((x,y,z),(rx,ry,rz),hand)
def R(x,y,z,ry=-12,rx=18,rz=14,hand="present"):
    return ((x,y,z),(rx,ry,rz),hand)
def mark(f,*,high=0,turn=0,openmouth=0,**params):
    pose(rig,f,**params)
    set_world_loc(rig,"CTRL_Root",(0,0,high))
    set_world_rot(rig,"CTRL_COG",0,0,turn)
    set_face(rig,mouth_open=openmouth)
    keyframe_all(rig,f)
# Listening: lead with the gaze, cup palm by face, breathe in.
mark(1)
mark(4,lean=-1,lift=.015,look_x=-.55,glance=.18,tilt=-4,smile=.5)
mark(10,sway=.067,lean=4,turn=-6,tilt=9,glance=.10,look_x=-.7,
     l=L(-.315,-.09,.39,-70,-20,-7,"open"),r=R(.18,-.21,-.055,hand="relaxed"),smile=.36)
mark(15,sway=.079,lean=5,turn=-7,tilt=12,glance=.08,look_x=-.62,
     l=L(-.33,-.105,.37,-70,-19,-7,"open"),r=R(.19,-.22,-.058,hand="relaxed"),smile=.49)
# Nod: diamond and body follow through with different timing.
mark(16)
mark(20,lean=-3,lift=.024,tilt=-4,l=L(-.11,-.16,.11),smile=.74)
mark(25,lean=10,lift=-.052,tilt=7,glance=-.38,blink=.91,smile=.93,
     l=L(-.154,-.245,-.03,hand="relaxed"),r=R(.18,-.27,-.11,hand="relaxed"))
mark(28,lean=10.4,lift=-.054,tilt=8,glance=-.4,blink=.12,smile=.86,
     l=L(-.162,-.246,-.036,hand="relaxed"),r=R(.18,-.27,-.11,hand="relaxed"))
# Compare two options by shifting the weight between palms.
mark(29)
mark(34,sway=-.028,turn=-4,lift=.016,look_x=-.67,glance=-.36,tilt=-5,
     l=L(-.04,-.2,.04),r=R(.14,-.27,.25,27,42,12,"open"))
mark(39,sway=-.046,turn=-6,lift=.024,look_x=-.8,glance=-.25,tilt=-10,
     l=L(-.069,-.195,-.015),r=R(.235,-.275,.49,38,53,16,"open"))
mark(44,sway=.01,turn=-2,look_x=.5,tilt=1,l=L(-.07,-.19,.168),r=R(.17,-.26,.33,32,39))
mark(50,sway=.059,turn=5,lift=.028,look_x=.82,glance=.1,tilt=10,
     l=L(-.154,-.23,.33,-52,-41,-8,"open"),r=R(.151,-.27,.13,17,29))
# Indicate a chart to screen left, eyes first.
mark(51)
mark(56,turn=-3,look_x=-.75,glance=.48,tilt=-6,l=L(-.168,-.16,.032),
     r=R(.26,-.24,.15,18,23,22,"relaxed"))
mark(62,turn=-8,sway=-.05,lean=-2,look_x=-.83,glance=.58,tilt=-12,
     l=L(-.19,-.15,-.04,hand="relaxed"),r=R(.20,-.26,.588,50,12,16,"point"),openmouth=.25)
mark(66,turn=-7,sway=-.062,lean=-1,look_x=-.7,glance=.5,tilt=-13,
     l=L(-.18,-.15,-.035,hand="relaxed"),r=R(.19,-.265,.575,49,12,18,"point"),openmouth=.1)
# Invite with both hands, open shoulders and smile.
mark(67)
mark(71,lift=-.035,lean=2,blink=.78,l=L(-.17,-.18,.012),r=R(.2,-.18,-.11))
mark(77,lift=.035,lean=-3,tilt=6,smile=.95,
     l=L(-.055,-.255,.32,-52,-42,-10,"open"),r=R(.16,-.25,.36,31,37,8,"open"),openmouth=.42)
mark(82,lift=.027,lean=-2,tilt=4,smile=.88,
     l=L(-.04,-.236,.302,-51,-42,-10,"open"),r=R(.136,-.247,.348,31,37,8,"open"),openmouth=.22)
# Spring on both feet: compress, push off, ballistic apex.
mark(83)
mark(87,lift=-.088,lean=4,blink=.6,tilt=-6,l=L(-.04,-.066,-.04),r=R(.12,-.11,-.18))
mark(90,lift=.04,lean=-1,high=.044,smile=.87,l=L(-.08,-.16,.17),r=R(.12,-.15,.18))
mark(94,lift=.024,lean=-3,high=.229,tilt=9,smile=.95,
     l=L(-.23,-.131,.407,-68,-25,-7,"open"),r=R(.18,-.174,.485,48,20,6,"open"),openmouth=.48)
# Read the chart below the presenter. Gaze leads the wrist.
mark(95)
mark(99,glance=-.65,look_x=.26,lean=3,tilt=3,smile=.44)
mark(105,sway=.045,turn=5,glance=-.8,look_x=.47,lean=6,tilt=8,
     l=L(-.28,-.29,.12,-45,-12,-12,"point"),r=R(.13,-.19,-.09,hand="relaxed"),smile=.61)
mark(110,sway=.052,turn=6,glance=-.89,look_x=.51,lean=8,tilt=7,
     l=L(-.31,-.34,-.03,-38,-8,-8,"point"),r=R(.14,-.2,-.08,hand="relaxed"),smile=.59)
# Reflect before changing a condition.
mark(111)
mark(115,lift=-.032,lean=3,blink=.92,tilt=-3,smile=.28)
mark(121,turn=-4,lift=.014,look_x=-.41,glance=.37,tilt=-9,smile=.21,
     r=R(.02,-.39,.24,16,30,16,"relaxed"),l=L(-.36,-.35,.04,-28,-64,4,"relaxed"))
mark(128,turn=-5,lift=.023,look_x=-.63,glance=.54,tilt=-12,smile=.31,
     r=R(-.025,-.41,.29,23,36,14,"relaxed"),l=L(-.51,-.39,.13,-18,-72,8,"relaxed"))
smooth(action)
scene.frame_start=111 if "--reflect" in sys.argv else 1
scene.frame_end=128
scene.render.filepath=str(out/"pose_")
scene.render.use_overwrite="--reflect" in sys.argv
bpy.ops.render.render(animation=True)
