#!/usr/bin/env python3
"""Convert robot_meshes.npz to compact binary for WebGL.

Output: firmware/data/robot.mesh (binary, gzipped for LittleFS)
Format per part (4 parts: base, link1, link2, link3):
  uint16 nVerts
  uint16 nFaces
  int16[nVerts*3]  positions (mm, quantized)
  int8[nVerts*3]   normals (unit vector * 127)
  uint16[nFaces*3] face indices

Header:
  4 bytes magic "RMSH"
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

def simplify_mesh(verts, faces, target_faces):
    """Simple mesh decimation by random face removal (keeps topology ok for display)."""
    if len(faces) <= target_faces:
        return verts, faces
    indices = np.random.choice(len(faces), target_faces, replace=False)
    indices.sort()
    new_faces = faces[indices]
    used = np.unique(new_faces.ravel())
    remap = np.zeros(len(verts), dtype=np.uint16)
    remap[used] = np.arange(len(used), dtype=np.uint16)
    return verts[used], remap[new_faces]

def main():
    npz_path = sys.argv[1] if len(sys.argv) > 1 else "hmi/robot_hmi/assets/meshes/robot_meshes.npz"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "firmware/data/robot.mesh"

    d = np.load(npz_path, allow_pickle=True)
    joints = d['joints'].astype(np.float32)

    parts = ['base', 'link1', 'link2', 'link3']
    target_per_part = 1200  # ~4800 total faces, good for mobile

    buf = bytearray()
    buf.extend(b'RMSH')
    buf.extend(struct.pack('<H', len(parts)))
    buf.extend(joints.tobytes())  # 36 bytes

    total_verts = 0
    total_faces = 0

    for part in parts:
        verts = d[f'{part}_v'].astype(np.float32)
        faces = d[f'{part}_f'].astype(np.uint16)

        verts, faces = simplify_mesh(verts, faces, target_per_part)
        normals = compute_vertex_normals(verts, faces)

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
