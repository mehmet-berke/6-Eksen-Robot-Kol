#!/usr/bin/env python3
"""Convert robot_meshes.npz to compact binary for WebGL.

Output: firmware/data/robot.mesh (binary, gzipped for LittleFS)
Format v2 per part (4 parts: base, link1, link2, link3):
  uint16 nVerts
  uint16 nFaces
  int16[nVerts*3]  positions (mm, quantized)
  int8[nVerts*3]   normals (unit vector * 127)
  uint16[nFaces*3] face indices
  uint8[nFaces]    material index per face (0=body, 1=joint, 2=motor)

Header:
  4 bytes magic "RMS2"  (v2 with materials)
  uint16 nParts (4)
  float32[3*3] joints (J2, J3, J4 positions, 36 bytes)
  Then nParts part blocks
"""
import sys, struct, gzip
import numpy as np

def compute_vertex_normals(verts, faces):
    """Compute smooth vertex normals from face geometry."""
    normals = np.zeros_like(verts)
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    face_normals = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(face_normals, axis=1, keepdims=True)
    norms[norms < 1e-8] = 1
    face_normals /= norms
    for i in range(3):
        np.add.at(normals, faces[:, i], face_normals)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    norms[norms < 1e-8] = 1
    normals /= norms
    return normals

def simplify_mesh(verts, faces, target_faces, materials=None):
    """Simple mesh decimation by random face removal (keeps topology ok for display)."""
    if len(faces) <= target_faces:
        return (verts, faces, materials) if materials is not None else (verts, faces, None)
    indices = np.random.choice(len(faces), target_faces, replace=False)
    indices.sort()
    new_faces = faces[indices]
    new_mats = materials[indices] if materials is not None else None
    used = np.unique(new_faces.ravel())
    remap = np.zeros(len(verts), dtype=np.uint16)
    remap[used] = np.arange(len(used), dtype=np.uint16)
    return verts[used], remap[new_faces], new_mats

def main():
    npz_path = sys.argv[1] if len(sys.argv) > 1 else "hmi/robot_hmi/assets/meshes/robot_meshes.npz"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "firmware/data/robot.mesh"

    d = np.load(npz_path, allow_pickle=True)
    joints = d['joints'].astype(np.float32)

    parts = ['base', 'link1', 'link2', 'link3']
    target_per_part = 2400  # ~9600 total faces, better quality with materials

    buf = bytearray()
    buf.extend(b'RMS2')
    buf.extend(struct.pack('<H', len(parts)))
    buf.extend(joints.tobytes())  # 36 bytes

    total_verts = 0
    total_faces = 0

    for part in parts:
        verts = d[f'{part}_v'].astype(np.float32)
        faces = d[f'{part}_f'].astype(np.uint16)
        mats_key = f'{part}_m'
        materials = d[mats_key].astype(np.uint8) if mats_key in d else None

        npz_norms_key = f'{part}_n'
        has_npz_normals = npz_norms_key in d

        verts, faces, materials = simplify_mesh(verts, faces, target_per_part, materials)

        if has_npz_normals:
            raw_normals = d[npz_norms_key]
            if raw_normals.dtype == np.int8:
                normals = raw_normals.astype(np.float32) / 127.0
            else:
                normals = raw_normals.astype(np.float32)
            if len(normals) != len(d[f'{part}_v']):
                normals = compute_vertex_normals(verts, faces)
            else:
                used = np.unique(faces.ravel())
                if len(normals) > len(verts):
                    remap = np.zeros(len(normals), dtype=np.uint16)
                    remap[used] = np.arange(len(used), dtype=np.uint16)
                    normals = normals[used]
                nrm = np.linalg.norm(normals, axis=1, keepdims=True)
                nrm[nrm < 1e-8] = 1
                normals /= nrm
        else:
            normals = compute_vertex_normals(verts, faces)

        if materials is None:
            materials = np.zeros(len(faces), dtype=np.uint8)

        nv = len(verts)
        nf = len(faces)
        total_verts += nv
        total_faces += nf

        pos_i16 = np.clip(verts, -32767, 32767).astype(np.int16)
        norm_i8 = np.clip(normals * 127, -127, 127).astype(np.int8)

        buf.extend(struct.pack('<HH', nv, nf))
        buf.extend(pos_i16.tobytes())
        buf.extend(norm_i8.tobytes())
        buf.extend(faces.tobytes())
        buf.extend(materials.tobytes())

    raw_size = len(buf)

    import os
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    # Write raw
    with open(out_path, 'wb') as f:
        f.write(buf)

    # Write gzipped
    gz_path = out_path + '.gz'
    with gzip.open(gz_path, 'wb', compresslevel=9) as f:
        f.write(buf)

    gz_size = os.path.getsize(gz_path)

    print(f"Parts: {len(parts)}")
    print(f"Total vertices: {total_verts}")
    print(f"Total faces: {total_faces}")
    print(f"Raw size: {raw_size} bytes ({raw_size/1024:.1f} KB)")
    print(f"Gzipped size: {gz_size} bytes ({gz_size/1024:.1f} KB)")
    print(f"Output: {out_path} and {gz_path}")

if __name__ == '__main__':
    main()
