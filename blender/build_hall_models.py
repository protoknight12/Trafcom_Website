"""Builds sites/hall/hall.glb - every model of the /factory3d page in one Draco-compressed file.

    blender -b --factory-startup -P blender/build_hall_models.py [-- machine_shop_02_1k.hdr]

The models are in hall_models.py (one function per key), helpers in hall_lib.py. For each model the soft contact shadows
(ambient occlusion) are baked into a small texture. With the optional HDRI (Poly Haven, CC0) it also writes the reduced
static/hall3d/env.hdr used for reflections. Made with Blender 5.3.
"""
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), 'static', 'hall3d')
sys.path.insert(0, HERE)
import hall_models  # noqa: E402
import shop_machines  # noqa: E402,F401  adds the shop's own machines to hall_models.MODELS

AO_NODE = 'glTF Material Output'            # group name the glTF exporter looks for


def setup():
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = 48
    sc.world = bpy.data.worlds.new('w')
    sc.world.light_settings.distance = .7
    bpy.ops.mesh.primitive_plane_add(size=30)
    floor = bpy.context.object
    floor.name = 'floor'
    g = bpy.data.node_groups.new(AO_NODE, 'ShaderNodeTree')
    g.interface.new_socket('Occlusion', in_out='INPUT', socket_type='NodeSocketFloat')
    return floor


def bake(ob, floor):
    """Own copies of the materials, each with the model's AO texture on its second UV map."""
    big = max(ob['dim']) > 1
    size = 512 if big else 128
    img = bpy.data.images.new('ao_' + ob.name.replace(':', '_'), size, size)
    img.colorspace_settings.name = 'Non-Color'
    ob.data.uv_layers.new(name='AO')
    ob.data.uv_layers.active = ob.data.uv_layers['AO']
    bpy.ops.object.select_all(action='DESELECT')
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=.004)
    bpy.ops.object.mode_set(mode='OBJECT')
    for slot in ob.material_slots:
        m = slot.material.copy()
        m.name = f'{slot.material.name}@{ob.name}'
        slot.material = m
        nt = m.node_tree
        t = nt.nodes.new('ShaderNodeTexImage')
        t.image = img
        u = nt.nodes.new('ShaderNodeUVMap')
        u.uv_map = 'AO'
        nt.links.new(u.outputs[0], t.inputs[0])
        for n in nt.nodes:
            n.select = False
        t.select = True
        nt.nodes.active = t
    floor.hide_render = ob.name.startswith('equip') and ob['dim'][2] < 1.3      # wall-hung things do not stand on a floor
    bpy.ops.object.bake(type='AO', margin=3)
    for slot in ob.material_slots:
        nt = slot.material.node_tree
        g = nt.nodes.new('ShaderNodeGroup')
        g.node_tree = bpy.data.node_groups[AO_NODE]
        nt.links.new(nt.nodes.active.outputs[0], g.inputs[0])
    img.pack()
    ob.data.uv_layers.active = ob.data.uv_layers['UVMap']


def main():
    os.makedirs(OUT, exist_ok=True)
    floor = setup()
    obs = []
    for key in hall_models.MODELS:
        ob = hall_models.build(key)
        for o in obs:
            o.hide_render = True
        bake(ob, floor)
        obs.append(ob)
        print('baked', key, flush=True)
    bpy.ops.object.select_all(action='DESELECT')
    for o in obs:
        o.select_set(True)
    path = os.path.join(os.path.dirname(HERE), 'sites', 'hall', 'hall.glb')     # not in static/: only employees may load it
    bpy.ops.export_scene.gltf(filepath=path, export_format='GLB', use_selection=True, export_extras=True, export_yup=True,
                              export_image_format='JPEG', export_jpeg_quality=80, export_animations=False,
                              export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=6)
    print('hall.glb', os.path.getsize(path) // 1024, 'KB')
    hdr = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    if hdr:
        img = bpy.data.images.load(hdr[0])
        img.scale(512, 256)
        img.file_format = 'HDR'
        img.save(filepath=os.path.join(OUT, 'env.hdr'))
        print('env.hdr', os.path.getsize(os.path.join(OUT, 'env.hdr')) // 1024, 'KB')


main()
