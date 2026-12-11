# -*- coding: utf-8 -*-
"""AC25 Snow Generator 1.0 — standalone Python 3.10+ GUI.
Windows: launch with pythonw.exe (or pyw) to avoid a console.
Required: numpy scipy trimesh. Optional: rhino3dm fast-simplification.
The three supplied geometry engines are embedded unchanged, in separate namespaces.
"""
import sys, os, math, types, threading, queue, json, re, traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

ENGINE_SOURCES = {
    'roof': (
        '"""Roof Snow Generator 4.3 | Archicad 25 | Python 3.10+\n'
        'Dependencies: py -m pip install numpy scipy trimesh\n'
        'Optional 3DM: py -m pip install rhino3dm\n'
        'Optional mesh simplification: py -m pip install fast-simplification\n'
        'Output: STL, 3DM, 3DS, OBJ. 3DS and OBJ require no extra packages.\n'
        'Run without arguments for GUI; --help for CLI.\n'
        '"""\n'
        'import argparse\n'
        'from pathlib import Path\n'
        'import numpy as np\n'
        'from scipy.ndimage import gaussian_filter, distance_transform_edt\n'
        'import trimesh\n'
        '\n'
        '\n'
        "UNIT_FACTORS={'km (STL ×1000)':1000.,'m':1.0,'cm':0.01,'mm':0.001,'ft':0.3048,'in':0.0254}\n"
        "AXES={'+Z':(2,1),'-Z':(2,-1),'+Y':(1,1),'-Y':(1,-1),'+X':(0,1),'-X':(0,-1)}\n"
        '\n'
        'def load_triangles(source):\n'
        '    mesh=trimesh.load_mesh(source,process=False)\n'
        '    if not isinstance(mesh,trimesh.Trimesh) or not len(mesh.faces):\n'
        "        raise ValueError('STL не містить трикутників.')\n"
        '    tri=np.array(mesh.triangles,dtype=float,copy=True)\n'
        "    if not np.isfinite(tri).all(): raise ValueError('STL містить некоректні координати.')\n"
        '    return tri\n'
        '\n'
        'def resolve_units(tri,units):\n'
        "    if units!='auto': return units\n"
        '    span=float(np.ptp(tri.reshape(-1,3),axis=0).max())\n'
        "    return 'km (STL ×1000)' if .002<=span<.2 else 'mm' if span>=1000 else 'cm' if span>=100 else 'm'\n"
        '\n'
        'def axis_matrix(axis):\n'
        '    i,sign=AXES[axis]\n'
        '    up=np.eye(3)[i]*sign\n'
        '    x=np.eye(3)[0 if i!=0 else 1]\n'
        '    y=np.cross(up,x)\n'
        '    return np.column_stack((x,y,up))\n'
        '\n'
        'def scale_factor(tri, units, actual_size=None):\n'
        '    raw_span=float(np.ptp(tri.reshape(-1,3),axis=0).max())\n'
        '    if not np.isfinite(raw_span) or raw_span<=0:\n'
        "        raise ValueError('Некоректні габарити STL.')\n"
        '    if actual_size is not None:\n'
        '        if not np.isfinite(actual_size) or actual_size<=0:\n'
        "            raise ValueError('Реальний найбільший габарит має бути додатним (у метрах).')\n"
        '        factor=actual_size/raw_span\n'
        "        return factor, f'1 STL = {factor:.8g} м (за реальним габаритом)'\n"
        '    chosen=resolve_units(tri,units)\n'
        '    return UNIT_FACTORS[chosen], chosen\n'
        '\n'
        '\n'
        "def inspect(source,units='auto',max_slope=75,actual_size=None):\n"
        '    tri=load_triangles(source)\n'
        '    factor,chosen=scale_factor(tri,units,actual_size)\n'
        '    span=np.ptp(tri.reshape(-1,3),axis=0)*factor\n'
        '    n=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]); norms=np.linalg.norm(n,axis=1)\n'
        '    active=norms>0\n'
        "    out=[f'Трикутників: {len(tri):,}; ненульових: {active.sum():,}',\n"
        "         f'Одиниці STL: {chosen}'+(' (припущення — перевірте)' if units=='auto' and actual_size is None else ''),\n"
        "         'Габарити X / Y / Z, м: '+ ' / '.join(f'{v:.4g}' for v in span)]\n"
        "    for i,a in enumerate('XYZ'):\n"
        '        ratio=np.divide(np.abs(n[:,i]),norms,out=np.zeros_like(norms),where=active)\n'
        '        slope=np.degrees(np.arccos(np.clip(ratio,0,1)))\n'
        '        ok=active&(slope<=max_slope+1e-6)\n'
        '        projected=np.abs(n[ok,i]).sum()*.5*factor**2\n'
        "        min_slope=f'{slope[active].min():.1f}°' if active.any() else '—'\n"
        "        out.append(f'{a}: придатних граней {ok.sum():,}; мін. нахил {min_slope}; сума проєкцій {projected:.3g} м²')\n"
        "    if span.max()<0.2: out.append('УВАГА: найбільший габарит менший за 0.2 м. Вкажіть реальний найбільший габарит даху в метрах.')\n"
        "    out.append('Знак осі (+/-) визначає верх; статистика граней сама його не встановлює.')\n"
        "    return '\\n'.join(out)\n"
        '\n'
        '\n'
        'from scipy.ndimage import label, find_objects, gaussian_filter1d\n'
        'import math\n'
        '\n'
        'ANGLES=np.array([0,10,20,25,30,40,50,60,75,89.])\n'
        'COVER=np.array([1,1,.97,.88,.76,.46,.22,.05,0,0])\n'
        'DEPTH=np.array([1,1,.95,.88,.76,.50,.26,.08,0,0])\n'
        '\n'
        'def raster(triangles,s):\n'
        '    hi=triangles.max(axis=(0,1)); nx,ny=np.maximum(2,np.ceil(hi[:2]/s).astype(int)+1)\n'
        "    if nx*ny>1_200_000: raise ValueError('Сітка надто велика. Зменште деталізацію.')\n"
        '    # Fit the grid to actual bounds, including both extreme edges.\n'
        '    dx,dy=hi[:2]/np.array([nx-1,ny-1]); dx=max(dx,1e-12); dy=max(dy,1e-12)\n'
        '    z=np.full((ny,nx),-np.inf); angle=np.full_like(z,90.); direction=np.zeros_like(z)\n'
        '    for a,b,c in triangles:\n'
        '        ab,ac=b-a,c-a; n=np.cross(ab,ac); det=n[2]\n'
        '        if abs(det)<1e-14: continue\n'
        '        ang=np.degrees(np.arctan2(np.hypot(*n[:2]),abs(det)))\n'
        '        az=np.arctan2(n[1]/det,n[0]/det) # downhill direction\n'
        '        x0,y0=np.maximum(0,np.ceil(np.min([a,b,c],axis=0)[:2]/[dx,dy]-1e-7).astype(int))\n'
        '        x1,y1=np.minimum([nx-1,ny-1],np.floor(np.max([a,b,c],axis=0)[:2]/[dx,dy]+1e-7).astype(int))\n'
        '        if x0>x1 or y0>y1: continue\n'
        '        xx=np.arange(x0,x1+1)[None,:]*dx-a[0]; yy=np.arange(y0,y1+1)[:,None]*dy-a[1]\n'
        '        u=(xx*ac[1]-yy*ac[0])/det; v=(ab[0]*yy-ab[1]*xx)/det\n'
        '        h=a[2]+u*ab[2]+v*ac[2]; sl=np.s_[y0:y1+1,x0:x1+1]\n'
        '        r=z[sl]; aa=angle[sl]; dd=direction[sl]\n'
        '        inside=(u>=-1e-7)&(v>=-1e-7)&(u+v<=1+1e-7)\n'
        '        use=inside&((h>r+1e-8)|((np.abs(h-r)<=1e-8)&(ang<aa)))\n'
        '        r[use]=h[use]; aa[use]=ang; dd[use]=az\n'
        '    return z,angle,direction,dx,dy\n'
        '\n'
        'def snow_fields(z,ang,az,valid,s,thick,coverage,uneven,slide,eave,seed,mode,retainers=(),spacing=None):\n'
        '    rng=np.random.default_rng(seed)\n'
        '    def noise(length):\n'
        "        a=gaussian_filter(rng.standard_normal(z.shape),max(.65,length/s),mode='reflect')\n"
        '        return (a-a[valid].mean())/max(a[valid].std(),1e-9)\n'
        '    patch=noise(.85)+.30*noise(.30); fine=noise(.16)\n'
        '    downhill=np.full_like(z,.5); reg=np.zeros(z.shape,dtype=np.int32); k=0\n'
        '    field=patch.copy()\n'
        '    # Group connected slope directions without splitting at exact pitch thresholds.\n'
        '    flat=valid&(ang<=10)\n'
        '    groups=[flat]\n'
        '    azbin=np.floor(((az+np.pi/8)%(2*np.pi))/(np.pi/4)).astype(int)\n'
        '    for b in range(8):\n'
        '        groups.append(valid&(ang>10)&(azbin==b))\n'
        "    effect=np.clip((ang-10)/20,0,1)*slide/100 if mode=='auto' else np.zeros_like(ang)\n"
        "    retain=1-(1-np.interp(ang,ANGLES,COVER))*slide/100 if mode=='auto' else np.ones_like(ang)\n"
        "    retention=1-(1-np.interp(ang,ANGLES,DEPTH))*slide/100 if mode=='auto' else np.ones_like(ang)\n"
        '    for g in groups:\n'
        '        if not g.any(): continue\n'
        '        lab,n=label(g)\n'
        '        for i,sl in enumerate(find_objects(lab),1):\n'
        '            if sl is None: continue\n'
        '            m=lab[sl]==i; h=z[sl][m]; k+=1; reg[sl][m]=k\n'
        '            mean_angle=float(np.mean(ang[sl][m]))\n'
        '            if h.max()-h.min()<=max(s*.15,.01) or mean_angle<=10: continue\n'
        '            d=1-(h-h.min())/(h.max()-h.min())\n'
        '            downhill[sl][m]=d\n'
        '            # Ridge front varies across the slope, rather than random circular holes.\n'
        '            theta=az[sl][m]; direction=np.arctan2(np.sin(theta).mean(),np.cos(theta).mean())\n'
        '            yy,xx=np.nonzero(m)\n'
        '            cross=s*(-xx*np.sin(direction)+yy*np.cos(direction))\n'
        '            cross-=cross.min()\n'
        '            sample_step=max(.08,s*.5)\n'
        '            count=max(3,int(np.ceil(cross.max()/sample_step))+2)\n'
        "            line=gaussian_filter1d(rng.standard_normal(count),max(.8,.65/sample_step),mode='reflect')\n"
        '            line=(line-line.mean())/max(line.std(),1e-9)\n'
        '            cross_noise=np.clip(np.interp(cross/sample_step,np.arange(count),line),-2,2)\n'
        '            intensity=effect[sl][m]\n'
        '            steep=np.clip((mean_angle-30)/25,0,1)\n'
        '            # At 25 degrees, one coherent irregular melt front is dominant.\n'
        '            slope_field=5.2*(d-.5)+(.45+.6*uneven/100)*cross_noise+(.16+.80*steep)*patch[sl][m]\n'
        '            field[sl][m]=(1-intensity)*patch[sl][m]+intensity*slope_field\n'
        '    # Build a continuous upslope drift around each detected guard or bracket.\n'
        '    bonus=np.zeros_like(z)\n'
        "    if retainers and mode=='auto':\n"
        '        dx,dy=spacing if spacing is not None else (s,s)\n'
        '        for r in retainers:\n'
        "            cx,cy,cz=r['center']; up=np.asarray(r['up']); cross=np.array([-up[1],up[0]])\n"
        "            reach=max(.40,min(1.15,thick*3+.32)); width=max(.27,r['length']*.55+.23)\n"
        '            rad=reach+width+.25\n'
        '            i0=max(0,int(np.floor((cx-rad)/dx))); i1=min(z.shape[1],int(np.ceil((cx+rad)/dx))+1)\n'
        '            j0=max(0,int(np.floor((cy-rad)/dy))); j1=min(z.shape[0],int(np.ceil((cy+rad)/dy))+1)\n'
        '            sl=np.s_[j0:j1,i0:i1]\n'
        '            x=np.arange(i0,i1)[None,:]*dx-cx; y=np.arange(j0,j1)[:,None]*dy-cy\n'
        '            along=x*up[0]+y*up[1]; lateral=x*cross[0]+y*cross[1]\n'
        '            along_profile=np.exp(-((along-.15)/np.where(along>=.15,reach*.60,.18))**2)\n'
        "            side_profile=np.exp(-(np.maximum(np.abs(lateral)-max(.08,r['length']*.5),0)/.25)**2)\n"
        '            aligned=(-np.cos(az[sl])*up[0]-np.sin(az[sl])*up[1])>.65\n'
        '            local=along_profile*side_profile*valid[sl]*(ang[sl]>10)*aligned\n'
        '            np.maximum(bonus[sl],local,out=bonus[sl])\n'
        '        field+=2.6*bonus\n'
        '    score=np.full_like(z,-10.)\n'
        '    for i,sl in enumerate(find_objects(reg),1):\n'
        '        if sl is None: continue\n'
        '        m=reg[sl]==i; vals=field[sl][m]; fraction=float(np.mean(retain[sl][m])*coverage/100)\n'
        '        if fraction>=.9999: score[sl][m]=1\n'
        '        elif fraction<=.0001: score[sl][m]=-1\n'
        '        else:\n'
        '            cut=np.quantile(vals,1-fraction); score[sl][m]=vals-cut\n'
        '    score[valid & (bonus>.38) & (score<0)]=.12\n'
        '    score[valid & (np.abs(score)<1e-7)]=1e-7\n'
        '    dist=distance_transform_edt(np.pad(valid&(score>0),1))[1:-1,1:-1]*s\n'
        '    # Taper over a wider band around exposed roof, avoiding thick vertical rims.\n'
        '    taper=np.clip(dist/max(.32,s*2.0),.08,1)\n'
        '    taper=taper*taper*(3-2*taper)\n'
        '    # More subtle broad height variation, plus short wavelength micro-relief.\n'
        '    variation=np.clip(1+uneven/100*(.18*patch+.18*fine),.40,1.65)\n'
        '    buildup=1+effect*(eave/100)*(1.3*downhill**4-.18)\n'
        '    depth=np.maximum(.002,thick*retention*variation*buildup*taper)\n'
        '    depth += thick*.95*bonus*taper\n'
        '    return score,depth\n'
        '\n'
        'def mesh_snow(z,angle,valid,score,depth,dx,dy,max_slope):\n'
        '    ny,nx=z.shape; ids=np.arange(nx*ny).reshape(z.shape)\n'
        '    a,b,c,d=ids[:-1,:-1],ids[:-1,1:],ids[1:,1:],ids[1:,:-1]\n'
        '    cells=valid[:-1,:-1]&valid[:-1,1:]&valid[1:,1:]&valid[1:,:-1]\n'
        '    zz=z.ravel(); ss=score.ravel()\n'
        '    for i,j,length in [(a,b,dx),(b,c,dy),(c,d,dx),(d,a,dy),(a,c,math.hypot(dx,dy))]:\n'
        "        with np.errstate(invalid='ignore'):\n"
        '            cells &= np.abs(zz[i]-zz[j])<=length*np.tan(np.radians(max_slope))+.008\n'
        '    while min(cells.shape)>1:\n'
        '        tl,tr,bl,br=cells[:-1,:-1],cells[:-1,1:],cells[1:,:-1],cells[1:,1:]\n'
        '        p=tl&br&~tr&~bl; q=tr&bl&~tl&~br\n'
        '        if not (p.any() or q.any()): break\n'
        '        cells[1:,1:][p]=False; cells[1:,:-1][q]=False\n'
        '    f=np.concatenate([np.stack([a,b,c],-1)[cells],np.stack([a,c,d],-1)[cells]])\n'
        "    if not len(f): raise ValueError('Поверхня надто вузька або крок завеликий. Збільште деталізацію.')\n"
        '    # Marching triangles: shared interpolated vertices at the snow/roof boundary.\n'
        '    pos=ss[f]>0; num=pos.sum(1); allf=[f[num==3]]; cut_edges=[]; pending=[]\n'
        '    for count in (1,2):\n'
        '        g=f[num==count]; flags=pos[num==count]\n'
        '        if not len(g): continue\n'
        '        pivot=np.argmax(flags if count==1 else ~flags,axis=1)\n'
        '        g=g[np.arange(len(g))[:,None],(pivot[:,None]+np.arange(3))%3]\n'
        '        if count==1: e=np.stack([g[:,[0,1]],g[:,[0,2]]],axis=1)\n'
        '        else: e=np.stack([g[:,[0,1]],g[:,[0,2]]],axis=1)\n'
        '        cut_edges.append(e.reshape(-1,2)); pending.append((count,g))\n'
        '    used=np.flatnonzero(valid.ravel()); mapping=np.full(nx*ny,-1,dtype=np.int64); mapping[used]=np.arange(len(used))\n'
        '    y,x=np.divmod(used,nx); base=np.column_stack([x*dx,y*dy,zz[used]])\n'
        '    dd=depth.ravel()[used]; k=len(base)\n'
        '    allf=[mapping[allf[0]]]\n'
        '    if cut_edges:\n'
        '        ed,inv=np.unique(np.sort(np.concatenate(cut_edges),axis=1),axis=0,return_inverse=True)\n'
        '        u,v=ed.T; t=np.clip(ss[u]/(ss[u]-ss[v]),1e-5,1-1e-5)\n'
        '        coords=base[mapping[u]]*(1-t[:,None])+base[mapping[v]]*t[:,None]\n'
        '        base=np.vstack([base,coords]); dd=np.r_[dd,np.full(len(ed),.002)]\n'
        '        offset=0\n'
        '        for count,g in pending:\n'
        '            e=inv[offset:offset+2*len(g)].reshape(-1,2)+k; offset+=2*len(g)\n'
        '            x,y=e.T; g=mapping[g]\n'
        '            if count==1: allf.append(np.column_stack([g[:,0],x,y]))\n'
        '            else: allf.extend([np.column_stack([x,g[:,1],g[:,2]]),np.column_stack([x,g[:,2],y])])\n'
        '    f=np.concatenate(allf)\n'
        "    if not len(f): raise ValueError('Сніг не утримується за цих параметрів. Збільште покриття або зменште вплив нахилу.')\n"
        '    used,local=np.unique(f,return_inverse=True); f=local.reshape(-1,3); base=base[used]; dd=dd[used]; k=len(base)\n'
        '    top=base.copy(); top[:,2]+=dd; base[:,2]-=.001\n'
        '    e=np.concatenate([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]]); _,ix,ec=np.unique(np.sort(e,axis=1),axis=0,return_index=True,return_counts=True)\n'
        '    p,q=e[ix[ec==1]].T\n'
        '    side=np.concatenate([np.column_stack([p,q,q+k]),np.column_stack([p,q+k,p+k])])\n'
        '    mesh=trimesh.Trimesh(vertices=np.vstack([base,top]),faces=np.concatenate([f+k,f[:,::-1],side]),process=False)\n'
        "    if not mesh.is_watertight or not mesh.is_winding_consistent: raise ValueError('Не вдалося замкнути геометрію. Змініть деталізацію або Seed.')\n"
        '    return mesh,float(np.sum(trimesh.triangles.area(mesh.triangles[:len(f)])))\n'
        '\n'
        'def make_mesh(tri,s,thickness,unevenness,coverage,max_slope,seed,slide,eave,mode,cap_tris=(),retainers=()):\n'
        '    z,angle,az,dx,dy=raster(tri,s); valid=np.isfinite(z)&(angle<=max_slope+1e-6)\n'
        '    if len(cap_tris):\n'
        '        cz,_,_,_,_=raster(np.concatenate([*cap_tris, np.broadcast_to(tri.max(axis=(0,1)),(1,3,3))]),s)\n'
        '        valid &= ~(np.isfinite(cz)&(cz>=z-.07))\n'
        "    if not valid.any(): raise ValueError('Немає придатних поверхонь. Перевірте вісь вгору та нахил.')\n"
        '    score,depth=snow_fields(z,angle,az,valid,max(dx,dy),thickness/1000,coverage,unevenness,slide,eave,seed,mode,retainers,(dx,dy))\n'
        '    mesh,area=mesh_snow(z,angle,valid,score,depth,dx,dy,max_slope)\n'
        '    return mesh, float(100*np.sum(valid&(score>0))/valid.sum()),area\n'
        '\n'
        'def export_3dm(mesh,path):\n'
        '    try: import rhino3dm as r\n'
        "    except ImportError: raise ValueError('Для 3DM встановіть бібліотеку: py -m pip install rhino3dm')\n"
        '    model=r.File3dm(); model.Settings.ModelUnitSystem=r.UnitSystem.Meters\n'
        '    rm=r.Mesh()\n'
        '    for x,y,z in mesh.vertices: rm.Vertices.Add(float(x),float(y),float(z))\n'
        '    for a,b,c in mesh.faces: rm.Faces.AddFace(int(a),int(b),int(c))\n'
        '    rm.Normals.ComputeNormals(); rm.Compact()\n'
        "    if not rm.IsValid: raise ValueError('Некоректна сітка 3DM.')\n"
        '    model.Objects.AddMesh(rm)\n'
        "    if not model.Write(str(path),5): raise OSError('Помилка запису 3DM.')\n"
        "    if r.File3dm.Read(str(path)) is None: raise OSError('Помилка перевірки 3DM.')\n"
        '\n'
        "OUTPUT_FORMATS = ('stl', '3dm', '3ds', 'obj')\n"
        "OUTPUT_FILTERS = [('STL', '*.stl'), ('Rhino 3DM', '*.3dm'), ('3D Studio', '*.3ds'), ('Wavefront OBJ', '*.obj')]\n"
        '\n'
        'def export_obj(mesh, path):\n'
        '    # OBJ has no built-in units/up-axis metadata. Physical metres, Z-up.\n'
        "    with open(path, 'w', encoding='ascii', newline='\\n') as out:\n"
        "        out.write('# Roof Snow Generator 4.3 | metres | Z-up\\no Snow\\n')\n"
        "        np.savetxt(out, mesh.vertices, fmt='v %.10g %.10g %.10g')\n"
        "        np.savetxt(out, mesh.vertex_normals, fmt='vn %.8g %.8g %.8g')\n"
        "        out.write('s 1\\n')\n"
        '        ids = mesh.faces + 1\n'
        "        np.savetxt(out, np.repeat(ids, 2, axis=1), fmt='f %d//%d %d//%d %d//%d')\n"
        '\n'
        'def export_3ds(mesh, path):\n'
        '    import struct\n'
        '    def chunk(tag, payload):\n'
        "        return struct.pack('<HI', tag, len(payload)+6) + payload\n"
        "    def pack_u16(n): return struct.pack('<H', n)\n"
        "    def pack_u32(n): return struct.pack('<I', n)\n"
        "    def pack_f32(n): return struct.pack('<f', n)\n"
        "    def name(s): return s.encode('ascii') + b'\\0'\n"
        '    # 3DS counts and indices are unsigned 16-bit. Split larger meshes.\n'
        "    vertices = np.asarray(mesh.vertices, dtype='<f4')\n"
        '    faces = np.asarray(mesh.faces, dtype=np.int64)\n'
        "    if not np.isfinite(vertices).all(): raise ValueError('Координати поза діапазоном 3DS.')\n"
        '    if len(vertices)<=65535 and len(faces)<=65535:\n'
        '        parts = [faces]\n'
        '    else:\n'
        '        # At most 60,000 distinct vertices for 20,000 triangles.\n'
        '        parts = [faces[i:i+20000] for i in range(0,len(faces),20000)]\n'
        '    objects=[]\n'
        '    for i,part in enumerate(parts):\n'
        '        used, inverse = np.unique(part, return_inverse=True)\n'
        "        local = inverse.reshape(-1,3).astype('<u2')\n"
        '        v = vertices[used]\n'
        '        # Face flags 7 = all three edges visible; group 1 = smooth shading.\n'
        "        face_data = np.column_stack([local, np.full(len(local),7,dtype='<u2')]).astype('<u2')\n"
        "        smoothing = chunk(0x4150, np.ones(len(local), dtype='<u4').tobytes())\n"
        "        material_group = chunk(0x4130, name('Snow') + pack_u16(len(local)) + np.arange(len(local),dtype='<u2').tobytes())\n"
        '        points = chunk(0x4110, pack_u16(len(v)) + v.tobytes())\n'
        '        polygons = chunk(0x4120, pack_u16(len(local)) + face_data.tobytes() + material_group + smoothing)\n'
        "        matrix = chunk(0x4160, struct.pack('<12f',1,0,0,0,1,0,0,0,1,0,0,0))\n"
        "        objects.append(chunk(0x4000, name(f'Snow{i+1:05d}') + chunk(0x4100, points+polygons+matrix)))\n"
        '    diffuse = chunk(0xA020, chunk(0x0011, bytes([245,248,255])))\n'
        "    material = chunk(0xAFFF, chunk(0xA000,name('Snow')) + diffuse)\n"
        '    # One coordinate unit is one metre, i.e. 39.3700787 inches.\n'
        "    editor = chunk(0x3D3D, chunk(0x3D3E,pack_u32(3)) + chunk(0x0100,pack_f32(1/0.0254)) + material + b''.join(objects))\n"
        '    data = chunk(0x4D4D, chunk(0x0002,pack_u32(3)) + editor)\n'
        '    Path(path).write_bytes(data)\n'
        '    return len(parts)\n'
        '\n'
        '\n'
        'def roof_components(tri):\n'
        '    m=trimesh.Trimesh(vertices=tri.reshape(-1,3),faces=np.arange(len(tri)*3).reshape(-1,3),process=False)\n'
        '    m.merge_vertices(digits_vertex=7)\n'
        '    return [p for p in m.split(only_watertight=False) if len(p.faces)]\n'
        '\n'
        'def eave_segments(tri):\n'
        '    # Horizontal low edges of inclined triangles; heuristic, not semantic roof edges.\n'
        '    n=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]); slope=np.degrees(np.arctan2(np.linalg.norm(n[:,:2],axis=1),np.abs(n[:,2])))\n'
        '    edges=[]\n'
        '    for t in tri[(slope>10)&(slope<70)]:\n'
        '        for i in range(3):\n'
        '            a,b,c=t[i],t[(i+1)%3],t[(i+2)%3]\n'
        '            if abs(a[2]-b[2])<.035 and c[2]>max(a[2],b[2])+.06 and np.linalg.norm(a[:2]-b[:2])>.35:\n'
        '                edges.append(np.array([a,b]))\n'
        '    if not edges: return np.empty((0,2,3))\n'
        '    # Drop duplicate projected edges (roof underside, overlapping triangles).\n'
        '    best={}\n'
        '    for e in edges:\n'
        '        k=tuple(sorted(tuple(np.round(v[:2],2)) for v in e))\n'
        '        if k not in best or e[:,2].mean()>best[k][:,2].mean(): best[k]=e\n'
        '    return np.array(list(best.values()))\n'
        '\n'
        'def nearest_eave(p,edges):\n'
        "    if not len(edges): return None,float('inf')\n"
        '    a=edges[:,0]; d=edges[:,1]-a\n'
        '    t=np.clip(np.sum((p[:2]-a[:,:2])*d[:,:2],axis=1)/np.maximum(np.sum(d[:,:2]**2,axis=1),1e-12),0,1)\n'
        '    q=a+d*t[:,None]; dist=np.linalg.norm(q[:,:2]-p[:2],axis=1)\n'
        '    # Distance in XY plus penalty for a different roof level.\n'
        '    i=int(np.argmin(dist+2*np.abs(q[:,2]-p[2])))\n'
        '    return q[i],float(dist[i])\n'
        '\n'
        'def cap_surface(part):\n'
        '    t=part.triangles; n=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]); norm=np.linalg.norm(n,axis=1)\n'
        '    # Closed solids: choose upward exterior faces, avoiding the underside of thin cap slabs.\n'
        '    nz=n[:,2] if part.is_watertight and part.is_winding_consistent and part.volume>0 else np.abs(n[:,2])\n'
        '    ok=(nz>=.94*norm)&(norm>1e-12)&(t[:,:,2].min(axis=1)>=part.bounds[1,2]-.012)\n'
        '    return t[ok].copy()\n'
        '\n'
        'def cap_mesh(part, thickness):\n'
        '    t=cap_surface(part)\n'
        '    if not len(t): return None\n'
        '    flip=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])[:,2]<0\n'
        '    t[flip]=t[flip][:,[0,2,1]]\n'
        '    m=trimesh.Trimesh(vertices=t.reshape(-1,3),faces=np.arange(t.size//3).reshape(-1,3),process=False); m.merge_vertices(digits_vertex=7)\n'
        '    m.update_faces(m.unique_faces()); m.remove_unreferenced_vertices()\n'
        '    # Conforming subdivision adds internal vertices for a rounded snow pillow.\n'
        '    # Uniform subdivisions avoid T-junctions on long/thin or perforated caps.\n'
        '    small=max(.05,min(np.ptp(m.vertices[:,:2],axis=0)))\n'
        '    longest=float(np.max(m.edges_unique_length))\n'
        '    levels=int(np.clip(np.ceil(np.log2(max(1,longest/(small/5)))),1,4))\n'
        '    while levels>0 and len(m.faces)*4**levels>1600: levels-=1\n'
        '    for _ in range(levels):\n'
        '        v,f=trimesh.remesh.subdivide(m.vertices,m.faces)\n'
        '        m=trimesh.Trimesh(vertices=v,faces=f,process=False)\n'
        '    f=m.faces; v=m.vertices.copy(); k=len(v)\n'
        '    e=np.concatenate([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]]); _,ix,c=np.unique(np.sort(e,axis=1),axis=0,return_index=True,return_counts=True)\n'
        '    if np.any(c>2) or not np.any(c==1): return None\n'
        '    p,q=e[ix[c==1]].T\n'
        '    distance=np.full(k,np.inf)\n'
        '    for a,b in zip(v[p,:2],v[q,:2]):\n'
        '        ab=b-a; tt=np.clip((v[:,:2]-a)@ab/max(ab@ab,1e-14),0,1)\n'
        '        distance=np.minimum(distance,np.linalg.norm(v[:,:2]-a-tt[:,None]*ab,axis=1))\n'
        '    # Dome rises from a thin rounded rim; preserve the exact support footprint.\n'
        '    peak=max(.09,thickness*1.65); edge=max(.012,min(.045,peak*.22))\n'
        '    d=np.clip(distance/max(small*.46,.015),0,1)\n'
        '    heights=edge+(peak-edge)*np.sin(d*np.pi/2)**.75\n'
        '    top=v.copy(); top[:,2]+=heights; v[:,2]-=.002\n'
        '    out=trimesh.Trimesh(vertices=np.vstack([v,top]),faces=np.concatenate([f+k,f[:,::-1],np.column_stack([p,q,q+k]),np.column_stack([p,q+k,p+k])]),process=False)\n'
        '    return out if out.is_watertight and out.is_winding_consistent and out.volume>0 else None\n'
        '\n'
        'def icicle(point,length,radius,rng,sides=6):\n'
        '    # Short irregular tapered rings, closed at both ends. Z is vertical.\n'
        '    z=np.array([0,.19,.53,.83]); r=radius*np.array([1,.82,.49,.21]); phi=np.arange(sides)*2*np.pi/sides\n'
        '    drift=rng.uniform(-.25,.25,2)*radius\n'
        '    v=np.array([[point[0]+np.cos(a)*rr+drift[0]*h,point[1]+np.sin(a)*rr+drift[1]*h,point[2]-length*h] for h,rr in zip(z,r) for a in phi])\n'
        '    v=np.vstack([v,point,[point[0]+drift[0],point[1]+drift[1],point[2]-length]])\n'
        '    f=[]\n'
        '    for i in range(sides):\n'
        '        j=(i+1)%sides; f.append([4*sides,i,j]); f.append([4*sides+1,3*sides+j,3*sides+i])\n'
        '        for k in range(3):\n'
        '            a=k*sides+i; b=k*sides+j; c=(k+1)*sides+j; d=(k+1)*sides+i\n'
        '            f.extend([[a,d,c],[a,c,b]])\n'
        '    m=trimesh.Trimesh(vertices=v,faces=f,process=False)\n'
        '    if m.volume<0: m.invert()\n'
        '    return m\n'
        '\n'
        'def roof_reference(tri):\n'
        '    n=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]); area=np.linalg.norm(n,axis=1)*.5\n'
        '    angle=np.degrees(np.arctan2(np.linalg.norm(n[:,:2],axis=1),np.abs(n[:,2])))\n'
        '    # Broad sloped faces exclude pipes, gutters and small fasteners, not ordinary flat ground.\n'
        '    big=(area>=.25)&(angle>10)&(angle<70)\n'
        '    if area[big].sum()>max(10.,.45*area[(angle>10)&(angle<70)].sum()) and len(tri)>500:\n'
        '        # If one pitch dominates, exclude the much steeper narrow gutter strips.\n'
        '        bins=np.arange(10,71,2); hist,_=np.histogram(angle[big],bins=bins,weights=area[big]); k=int(hist.argmax()); pitch=(bins[k]+bins[k+1])*.5\n'
        '        same=big&(np.abs(angle-pitch)<3)\n'
        '        if area[same].sum()>.90*area[big].sum(): big=same\n'
        '        return tri[big]\n'
        '    return tri\n'
        '\n'
        'def winter_features(tri,thickness,seed,caps=True,ice=True,ice_density=1.5,ice_length=300,fallback=True,feature_budget=6000,guards=True):\n'
        '    from scipy.spatial import cKDTree\n'
        '    parts=roof_components(tri)\n'
        '    roof=[p for p in parts if min(p.extents[:2])>=.65 and max(p.extents[:2])>=2.0]\n'
        '    ref=np.concatenate([p.triangles for p in roof]) if roof else tri\n'
        '    # Prefer broad roof facets for the reference height, ignoring attached fine geometry.\n'
        '    nn=np.cross(ref[:,1]-ref[:,0],ref[:,2]-ref[:,0]); area=np.linalg.norm(nn,axis=1)*.5\n'
        '    slopes=np.degrees(np.arctan2(np.linalg.norm(nn[:,:2],axis=1),np.abs(nn[:,2])))\n'
        '    broad=(area>=.08)&(slopes<70)\n'
        '    if broad.any() and area[broad].sum()>=.60*area[slopes<70].sum(): ref=ref[broad]\n'
        '    preferred=roof_reference(tri)\n'
        '    if len(preferred)<len(tri): ref=preferred\n'
        '    edges=eave_segments(ref)\n'
        '    z,ang,az,dx,dy=raster(ref,max(.07,math.sqrt(np.prod(np.ptp(tri.reshape(-1,3),axis=0)[:2])/230000)))\n'
        '    valid=np.isfinite(z); jj,ii=np.where(valid)\n'
        '    if not len(ii): return [],[],[],[],dict(components=len(parts),caps=0,gutters=0,icicles=0,retainers=0,approximate=False,eave_points=0)\n'
        '    xy=np.column_stack([ii*dx,jj*dy]); tree=cKDTree(xy)\n'
        '    def sample(points):\n'
        '        points=np.atleast_2d(points); dist,idx=tree.query(points)\n'
        '        j,i=jj[idx],ii[idx]; a=ang[j,i]; direction=az[j,i]; delta=points-xy[idx]\n'
        '        h=z[j,i]-np.tan(np.radians(a))*(delta[:,0]*np.cos(direction)+delta[:,1]*np.sin(direction))\n'
        '        return h,a,direction,dist\n'
        '    # Exterior downhill boundary nodes, including segmented/triangulated and rotated eaves.\n'
        '    padded=np.pad(valid,1); boundary=np.zeros_like(valid)\n'
        '    for oy,ox in [(0,1),(0,-1),(1,0),(-1,0),(1,1),(1,-1),(-1,1),(-1,-1)]:\n'
        '        outside=~padded[1+oy:1+oy+valid.shape[0],1+ox:1+ox+valid.shape[1]]\n'
        '        facing=(np.cos(az)*ox+np.sin(az)*oy)/math.hypot(ox,oy)>.55\n'
        '        boundary|=valid&outside&facing&(ang>10)&(ang<70)\n'
        '    bj,bi=np.where(boundary); boundary_xyz=np.column_stack([bi*dx,bj*dy,z[bj,bi]])\n'
        '    # Keep only edge segments near exterior downhill nodes; reject internal horizontal triangulation seams.\n'
        '    if len(boundary_xyz) and len(edges):\n'
        '        et=cKDTree(boundary_xyz[:,:2]); mids=edges.mean(axis=1)\n'
        '        edges=edges[et.query(mids[:,:2])[0]<max(.24,3*max(dx,dy))]\n'
        '    cap_parts=[]; cap_tris=[]; gutters=[]; anchors=[]; retainers=[]; cap_candidates=[]; long_guards=[]; network_edges=[]; rng=np.random.default_rng(seed+729)\n'
        '    for p in parts:\n'
        '        lo,hi=p.bounds; w,h,d=p.extents; center=p.bounds.mean(axis=0); v=p.vertices\n'
        '        bh,ba,baz,bd=sample(center[:2]); base_h=float(bh[0]); pitch=float(ba[0]); direction=float(baz[0]); near=float(bd[0])<.27\n'
        '        gap=hi[2]-base_h\n'
        '        if caps and near and .08<=min(w,h) and max(w,h)<=2.0 and gap>.20 and len(cap_surface(p)):\n'
        '            cap_candidates.append(p)\n'
        '        xyv=v[:,:2]-center[:2]\n'
        '        _,_,vh=np.linalg.svd(xyv,full_matrices=False); u=vh[0]; perp=np.array([-u[1],u[0]])\n'
        '        along=xyv@u; cross=xyv@perp; length=np.ptp(along); width=np.ptp(cross)\n'
        '        # Connected gutter contour: horizontal upper lip segments outside the roof footprint.\n'
        '        if ice and d<=.60 and max(w,h)>2 and len(boundary_xyz):\n'
        '            ee=v[p.edges_unique]; vec=ee[:,1]-ee[:,0]; lengths=np.linalg.norm(vec[:,:2],axis=1)\n'
        '            cand=ee[(lengths>.5)&(np.abs(vec[:,2])<.008)&(ee[:,:,2].min(axis=1)>hi[2]-.012)]\n'
        '            if len(cand):\n'
        '                mids=cand.mean(axis=1); hh,aa,dd,di=sample(mids[:,:2]); bdist=cKDTree(boundary_xyz[:,:2]).query(mids[:,:2])[0]\n'
        '                # The outer lip is outside the broad roof; keep edges at the eave level.\n'
        '                good=(di>.10)&(di<.65)&(bdist<.75)&(aa>10)&(np.abs(mids[:,2]-hh)<.55)\n'
        '                for edge in cand[good]: network_edges.append(edge)\n'
        '        # A pair of long horizontal tubular rails is a strong guard signature.\n'
        '        if guards and near and 10<pitch<70 and length>=.7 and .012<=width<=.14 and d<=.18:\n'
        '            heights,_,_,distv=sample(v[:,:2]); delta=v[:,2]-heights\n'
        '            up=-np.array([np.cos(direction),np.sin(direction)])\n'
        '            if abs(np.dot(up,u))<.25 and np.quantile(distv,.75)<.25 and .025<=np.median(delta)<=.65 and np.quantile(delta,.1)>-.06:\n'
        '                long_guards.append(dict(center=np.array([center[0],center[1],base_h]),up=up,length=float(length),width=float(width)))\n'
        '                continue\n'
        '        # Guards include small U-hooks, brackets and long tubular bars. Use local roof plane at vertices.\n'
        '        if guards and near and 10<pitch<70 and .045<=length<=12 and .008<=width<=.85 and d<=max(.75,length*.7) and gap>=.018:\n'
        '            heights,_,_,dist=sample(v[:,:2]); delta=v[:,2]-heights\n'
        '            if np.quantile(dist,.75)<.28 and -.16<=np.quantile(delta,.10)<=.28 and .025<=np.quantile(delta,.90)<=.65 and max(w,h)<=12 and (min(w,h)<.45 or width<.45):\n'
        '                up=-np.array([np.cos(direction),np.sin(direction)])\n'
        '                crossdir=np.array([-up[1],up[0]])\n'
        '                retainers.append(dict(center=np.array([center[0],center[1],base_h]),up=up,length=float(max(.10,np.ptp(xyv@crossdir))),width=float(max(width,.02))))\n'
        '        if not ice or d>.8 or length<.35 or not .015<=width<=.85 or length<2.0*max(width,1e-6): continue\n'
        '        q,dist=nearest_eave(center,edges)\n'
        '        if q is None and len(boundary_xyz):\n'
        '            di,ix=cKDTree(boundary_xyz[:,:2]).query(center[:2]); q=boundary_xyz[ix]; dist=di\n'
        '        if q is None or dist>.65 or abs(q[2]-center[2])>.65: continue\n'
        '        # Reject roof guards and pieces well above the edge.\n'
        '        if near and gap>.22 and dist>.20: continue\n'
        '        outward=1 if np.dot(center[:2]-q[:2],perp)>=0 else -1\n'
        '        t=p.triangles; ta=(t[:,:,:2]-center[:2])@u\n'
        '        count=min(600,max(1,int(length*ice_density+rng.random()))) if ice_density>0 else 0\n'
        '        initial=len(anchors)\n'
        '        for ss in np.linspace(along.min()+length/(2*max(count,1)),along.max()-length/(2*max(count,1)),count):\n'
        '            ss+=rng.uniform(-.20,.20)*length/max(count,1); pts=[]\n'
        '            for i,j in ((0,1),(1,2),(2,0)):\n'
        '                ai,aj=ta[:,i],ta[:,j]; mask=((ai-ss)*(aj-ss)<=0)&(np.abs(aj-ai)>1e-10)\n'
        '                if mask.any():\n'
        '                    f=(ss-ai[mask])/(aj[mask]-ai[mask]); pts.extend(t[mask,i]+f[:,None]*(t[mask,j]-t[mask,i]))\n'
        '            if not pts: continue\n'
        '            pts=np.array(pts); c=(pts[:,:2]-center[:2])@perp*outward\n'
        '            outer=pts[c>=c.max()-max(.015,width*.15)]\n'
        '            anchor=outer[np.argmin(outer[:,2])].copy(); anchor[2]+=.012; anchors.append(anchor)\n'
        '        if len(anchors)>initial: gutters.append(p)\n'
        '    if network_edges:\n'
        '        # Deduplicate contour edges and distribute anchors on the actual outer lip.\n'
        '        unique_edges={tuple(sorted(tuple(np.round(x,3)) for x in edge)):edge for edge in network_edges}\n'
        '        network_edges=list(unique_edges.values()); anchors=[]; gutters=[]\n'
        '        for a,b in network_edges:\n'
        '            length=np.linalg.norm(b[:2]-a[:2]); count=int(length*ice_density+.5)\n'
        '            for j in range(count):\n'
        '                pt=a+(j+.5+rng.uniform(-.25,.25))/count*(b-a); pt[2]+=.008; anchors.append(pt)\n'
        '        gutters=network_edges\n'
        '    # Merge paired rails into a single guard run, rejecting redundant brackets near them.\n'
        '    merged=[]\n'
        "    for r in sorted(long_guards,key=lambda r:-r['length']):\n"
        "        if any(np.linalg.norm(r['center'][:2]-q['center'][:2])<.22 and abs(r['length']-q['length'])<.25 for q in merged): continue\n"
        '        merged.append(r)\n'
        '    if merged:\n'
        '        retainers=merged\n'
        '    # Choose uppermost overlapping caps (do not cap the chimney underneath its cover).\n'
        '    for p in sorted(cap_candidates,key=lambda x:-x.bounds[1,2]):\n'
        '        center=p.bounds.mean(axis=0)\n'
        '        if any(np.all(center[:2]>=q[0,:2]-.03) and np.all(center[:2]<=q[1,:2]+.03) for q in [m.bounds for m in cap_parts]): continue\n'
        '        cap=cap_mesh(p,thickness/1000)\n'
        '        if cap is not None and sum(len(m.faces) for m in cap_parts)+len(cap.faces)<=feature_budget*.60:\n'
        '            cap_parts.append(cap); cap_tris.append(cap_surface(p))\n'
        '    approximated=False\n'
        '    if ice and fallback and ice_density>0 and not network_edges:\n'
        '        # Real gutter anchors take priority. Add only uncovered portions of eaves.\n'
        '        existing=np.asarray(anchors).reshape(-1,3); atree=cKDTree(existing[:,:2]) if len(existing) else None\n'
        '        spacing=1/ice_density\n'
        '        candidates=[]\n'
        '        for a,b in edges:\n'
        '            length=np.linalg.norm(b[:2]-a[:2]); count=min(600,max(1,int(length*ice_density+.5)))\n'
        '            for j in range(count): candidates.append(a+(j+.5+rng.uniform(-.22,.22))/count*(b-a))\n'
        '        # Raster fallback also covers eaves with no long horizontal triangle edges.\n'
        '        if len(boundary_xyz): candidates.extend(boundary_xyz[rng.permutation(len(boundary_xyz))])\n'
        '        selected=[]\n'
        '        for pp in candidates:\n'
        '            pp=np.array(pp,copy=True)\n'
        '            if atree is not None and atree.query(pp[:2])[0]<max(.35,spacing*.85): continue\n'
        '            if selected and np.min(np.linalg.norm(np.array(selected)[:,:2]-pp[:2],axis=1))<spacing*.85: continue\n'
        '            pp[2]+=.012; selected.append(pp)\n'
        '        if selected: anchors.extend(selected); approximated=True\n'
        '    # Retain separate guard positions but remove exact duplicates.\n'
        "    unique={tuple(np.round(r['center']/.06).astype(int)):r for r in retainers}; retainers=list(unique.values())\n"
        '    ice_parts=[]; occupied=set(); cap_faces=sum(len(m.faces) for m in cap_parts)\n'
        '    max_ice=max(0,(feature_budget-cap_faces)//48)\n'
        '    for pp in anchors:\n'
        '        key=tuple(np.round(pp/.09).astype(int))\n'
        '        if key in occupied: continue\n'
        '        if len(ice_parts)>=max_ice: break\n'
        '        occupied.add(key)\n'
        '        length=ice_length/1000*rng.uniform(.38,1.0); radius=np.clip(length*rng.uniform(.055,.095),.005,.032)\n'
        '        ice_parts.append(icicle(pp,length,radius,rng))\n'
        '    return cap_parts,cap_tris,ice_parts,retainers,dict(components=len(parts),caps=len(cap_parts),gutters=len(gutters),icicles=len(ice_parts),retainers=len(retainers),approximate=approximated,eave_points=len(boundary_xyz))\n'
        '\n'
        "def generate(source,destination,thickness=70,unevenness=35,coverage=100,detail=45,optimize=70,budget=30000,max_slope=75,seed=42,units='auto',up='+Z',actual_size=None,slide=100,eave=70,mode='auto',caps=True,ice=True,ice_density=1.5,ice_length=300,fallback=True,separate_ice=False,guards=True):\n"
        '    source,destination=Path(source),Path(destination)\n'
        "    if source.resolve()==destination.resolve() or source.suffix.lower()!='.stl' or destination.suffix.lower().lstrip('.') not in OUTPUT_FORMATS: raise ValueError('Вхід: STL; вихід: STL, 3DM, 3DS або OBJ.')\n"
        "    if not (0<thickness<=2000 and 0<coverage<=100 and all(0<=v<=100 for v in (unevenness,detail,slide,eave)) and 0<=optimize<=95 and 100<=budget<=2000000 and 0<=max_slope<89 and seed>=0 and mode in ('auto','flat')): raise ValueError('Некоректні параметри.')\n"
        '    tri=load_triangles(source); factor,chosen=scale_factor(tri,units,actual_size)\n'
        "    if np.ptp(tri.reshape(-1,3),axis=0).max()*factor<.2 and actual_size is None: raise ValueError('Дуже малий масштаб. Вкажіть реальний максимальний габарит у метрах.')\n"
        '    scaled_span=np.ptp(tri.reshape(-1,3),axis=0).max()*factor\n'
        "    if scaled_span>1000: raise ValueError(f'Габарит {scaled_span:.1f} м — перевірте масштаб STL. Для M14Dax використайте auto без ручного габариту, або 28.016 м.')\n"
        '    transform=axis_matrix(up); tri=(tri@transform)*factor; origin=tri.min(axis=(0,1)); tri-=origin\n'
        '    span=tri.max(axis=(0,1));\n'
        "    if min(span[:2])<1e-8: raise ValueError('Немає горизонтальної проєкції. Перевірте вісь.')\n"
        "    if not (0<=ice_density<=12 and 20<=ice_length<=1500): raise ValueError('Перевірте параметри бурульок.')\n"
        '    cap_parts,cap_tris,ice_parts,retainers,features=winter_features(tri,thickness,seed,caps,ice,ice_density,ice_length,fallback,min(budget//3,20000),guards) if caps or ice or guards else ([],[],[],[],dict(components=0,caps=0,gutters=0,icicles=0,retainers=0,approximate=False,eave_points=0))\n'
        '    extra_faces=sum(len(m.faces) for m in cap_parts+ice_parts); total_budget=budget; budget-=extra_faces\n'
        '    nominal=.4*(.05/.4)**(detail/100) # 400 to 50 mm\n'
        '    s=max(nominal,math.sqrt(span[0]*span[1]/500000),max(span[:2])/100000)\n'
        '    while (math.ceil(span[0]/s)+1)*(math.ceil(span[1]/s)+1)>1000000: s*=1.3\n'
        '    base_tri=roof_reference(tri) if guards or caps or ice else tri\n'
        '    # Add a degenerate corner to align raster bounds with the cap raster.\n'
        '    base_tri=np.concatenate([base_tri,np.broadcast_to(tri.max(axis=(0,1)),(1,3,3))])\n'
        '    params=(thickness,unevenness,coverage,max_slope,seed,slide,eave,mode,cap_tris)\n'
        "    mesh,cov,area=make_mesh(base_tri,s,*params,retainers=retainers); before=len(mesh.faces); method='без спрощення'; initial_step=s\n"
        '    target=min(budget,max(100,math.ceil(before*(1-optimize/100))))\n'
        '    if before>target:\n'
        '        # Optional QEM keeps geometry on smoother areas with fewer triangles.\n'
        '        try:\n'
        '            import fast_simplification\n'
        '            reduced=mesh.simplify_quadric_decimation(face_count=target)\n'
        '            if len(reduced.faces)<=budget and len(reduced.faces)<before and reduced.is_watertight and reduced.is_winding_consistent and reduced.volume>0 and .85<=reduced.volume/mesh.volume<=1.15:\n'
        "                mesh=reduced; method='QEM (спрощення сітки)'\n"
        '        except (ImportError,AttributeError,ValueError,RuntimeError,TypeError): pass\n'
        "        if method=='без спрощення':\n"
        "            method='укрупнення сітки'; best=mesh if before<=budget else None; best_cov=cov; best_s=s\n"
        '            for _ in range(12):\n'
        '                if len(mesh.faces)<=target: break\n'
        '                s*=max(1.15,math.sqrt(len(mesh.faces)/target)*1.06)\n'
        '                if s>min(span[:2])*.8: break\n'
        '                try: new,new_cov,area=make_mesh(base_tri,s,*params,retainers=retainers)\n'
        '                except ValueError: break\n'
        '                if len(new.faces)<len(mesh.faces): mesh,cov=new,new_cov\n'
        '                if len(mesh.faces)<=budget: best,best_cov,best_s=mesh,cov,s\n'
        '            if best is not None: mesh,cov,s=best,best_cov,best_s\n'
        "            if len(mesh.faces)>budget: raise ValueError('Ліміт полігонів надто малий для цієї форми. Збільште ліміт або зменште покриття.')\n"
        "    if len(mesh.faces)>budget: raise ValueError('Не вдалося виконати ліміт полігонів.')\n"
        '    def write(m,path):\n'
        '        m.vertices+=origin\n'
        '        fmt=path.suffix.lower()\n'
        "        if fmt=='.3dm': export_3dm(m,path)\n"
        "        elif fmt=='.obj': export_obj(m,path)\n"
        "        elif fmt=='.3ds': export_3ds(m,path)\n"
        '        else:\n'
        "            m.vertices=(m.vertices@transform.T)/factor; m.export(path,file_type='stl')\n"
        "    ice_path=destination.with_name(destination.stem+'_ice'+destination.suffix) if ice_parts and separate_ice else None\n"
        "    if ice_path is not None and ice_path.resolve()==source.resolve(): raise ValueError('Файл бурульок збігається з вхідним STL.')\n"
        '    snow=trimesh.util.concatenate([mesh]+cap_parts+([] if ice_path else ice_parts))\n'
        '    write(snow,destination)\n'
        '    if ice_path: write(trimesh.util.concatenate(ice_parts),ice_path)\n'
        "    return dict(before=before+extra_faces,triangles=len(mesh.faces)+extra_faces,coverage=round(cov,1),step=round(s*1000,1),initial_step=round(initial_step*1000,1),method=method,watertight=bool(snow.is_watertight and all(m.is_watertight for m in ice_parts)),units=chosen,up=up,path=str(destination),ice_path=str(ice_path) if ice_path else '',**features)\n"
        '\n'
        '\n'
    ),
    'terrace': (
        '"""Terrace Snow Generator 1.0 | Archicad 25 | Python 3.10+\n'
        'py -m pip install numpy scipy trimesh\n'
        'Optional: fast-simplification, rhino3dm. Launch with no arguments for GUI.\n'
        '"""\n'
        'import argparse, math\n'
        'from pathlib import Path\n'
        'import numpy as np\n'
        'import trimesh\n'
        'from scipy.ndimage import gaussian_filter, distance_transform_edt, binary_fill_holes, label\n'
        '\n'
        "UNIT_FACTORS={'km (STL ×1000)':1000.,'m':1.0,'cm':0.01,'mm':0.001,'ft':0.3048,'in':0.0254}\n"
        "AXES={'+Z':(2,1),'-Z':(2,-1),'+Y':(1,1),'-Y':(1,-1),'+X':(0,1),'-X':(0,-1)}\n"
        '\n'
        'def load_triangles(source):\n'
        '    mesh=trimesh.load_mesh(source,process=False)\n'
        '    if not isinstance(mesh,trimesh.Trimesh) or not len(mesh.faces):\n'
        "        raise ValueError('STL не містить трикутників.')\n"
        '    tri=np.array(mesh.triangles,dtype=float,copy=True)\n'
        "    if not np.isfinite(tri).all(): raise ValueError('STL містить некоректні координати.')\n"
        '    return tri\n'
        '\n'
        'def resolve_units(tri,units):\n'
        "    if units!='auto': return units\n"
        '    span=float(np.ptp(tri.reshape(-1,3),axis=0).max())\n'
        "    return 'km (STL ×1000)' if .002<=span<.2 else 'mm' if span>=1000 else 'cm' if span>=100 else 'm'\n"
        '\n'
        'def axis_matrix(axis):\n'
        '    i,sign=AXES[axis]\n'
        '    up=np.eye(3)[i]*sign\n'
        '    x=np.eye(3)[0 if i!=0 else 1]\n'
        '    y=np.cross(up,x)\n'
        '    return np.column_stack((x,y,up))\n'
        '\n'
        'def scale_factor(tri, units, actual_size=None):\n'
        '    raw_span=float(np.ptp(tri.reshape(-1,3),axis=0).max())\n'
        '    if not np.isfinite(raw_span) or raw_span<=0:\n'
        "        raise ValueError('Некоректні габарити STL.')\n"
        '    if actual_size is not None:\n'
        '        if not np.isfinite(actual_size) or actual_size<=0:\n'
        "            raise ValueError('Реальний найбільший габарит має бути додатним (у метрах).')\n"
        '        factor=actual_size/raw_span\n'
        "        return factor, f'1 STL = {factor:.8g} м (за реальним габаритом)'\n"
        '    chosen=resolve_units(tri,units)\n'
        '    return UNIT_FACTORS[chosen], chosen\n'
        '\n'
        '\n'
        'def raster(triangles,s,bounds=None):\n'
        '    hi=triangles.max(axis=(0,1)) if bounds is None else bounds; nx,ny=np.maximum(2,np.ceil(hi[:2]/s).astype(int)+1)\n'
        "    if nx*ny>3_000_000: raise ValueError('Сітка надто велика. Зменште деталізацію.')\n"
        '    # Fit the grid to actual bounds, including both extreme edges.\n'
        '    dx,dy=hi[:2]/np.array([nx-1,ny-1]); dx=max(dx,1e-12); dy=max(dy,1e-12)\n'
        '    z=np.full((ny,nx),-np.inf); angle=np.full_like(z,90.); direction=np.zeros_like(z)\n'
        '    for a,b,c in triangles:\n'
        '        ab,ac=b-a,c-a; n=np.cross(ab,ac); det=n[2]\n'
        '        if abs(det)<1e-14: continue\n'
        '        ang=np.degrees(np.arctan2(np.hypot(*n[:2]),abs(det)))\n'
        '        az=np.arctan2(n[1]/det,n[0]/det) # downhill direction\n'
        '        x0,y0=np.maximum(0,np.ceil(np.min([a,b,c],axis=0)[:2]/[dx,dy]-1e-7).astype(int))\n'
        '        x1,y1=np.minimum([nx-1,ny-1],np.floor(np.max([a,b,c],axis=0)[:2]/[dx,dy]+1e-7).astype(int))\n'
        '        if x0>x1 or y0>y1: continue\n'
        '        xx=np.arange(x0,x1+1)[None,:]*dx-a[0]; yy=np.arange(y0,y1+1)[:,None]*dy-a[1]\n'
        '        u=(xx*ac[1]-yy*ac[0])/det; v=(ab[0]*yy-ab[1]*xx)/det\n'
        '        h=a[2]+u*ab[2]+v*ac[2]; sl=np.s_[y0:y1+1,x0:x1+1]\n'
        '        r=z[sl]; aa=angle[sl]; dd=direction[sl]\n'
        '        inside=(u>=-1e-7)&(v>=-1e-7)&(u+v<=1+1e-7)\n'
        '        use=inside&((h>r+1e-8)|((np.abs(h-r)<=1e-8)&(ang<aa)))\n'
        '        r[use]=h[use]; aa[use]=ang; dd[use]=az\n'
        '    return z,angle,direction,dx,dy\n'
        '\n'
        'def adaptive_faces(cells, settings):\n'
        '    """Conforming quadtree-like partition; all shared edge vertices are stitched."""\n'
        '    from collections import defaultdict\n'
        '    from bisect import bisect_left,bisect_right\n'
        '    refine, fine, coarse=settings\n'
        '    ny,nx=cells.shape; pitch=nx+1\n'
        '    def integral(a):\n'
        '        return np.pad(a.astype(np.int32).cumsum(0,dtype=np.int32).cumsum(1,dtype=np.int32),((1,0),(1,0)))\n'
        '    ci=integral(cells); ri=integral(refine)\n'
        '    def count(a,x,y,X,Y): return int(a[Y,X]-a[y,X]-a[Y,x]+a[y,x])\n'
        '    leaves=[]\n'
        '    def visit(x,y,X,Y):\n'
        '        w,h=X-x,Y-y; n=count(ci,x,y,X,Y)\n'
        '        if not n: return\n'
        '        limit=fine if count(ri,x,y,X,Y) else coarse\n'
        '        if n==w*h and ((w==h==1) or (min(w,h)>=2 and max(w,h)<=limit)):\n'
        '            leaves.append((x,y,X,Y)); return\n'
        '        if w>=h and w>1:\n'
        '            mid=(x+X)//2; visit(x,y,mid,Y); visit(mid,y,X,Y)\n'
        '        elif h>1:\n'
        '            mid=(y+Y)//2; visit(x,y,X,mid); visit(x,mid,X,Y)\n'
        '        else: leaves.append((x,y,X,Y))\n'
        '    visit(0,0,nx,ny)\n'
        '    rows=defaultdict(set); cols=defaultdict(set)\n'
        '    for x,y,X,Y in leaves:\n'
        '        for a,b in ((x,y),(X,y),(X,Y),(x,Y)):\n'
        '            rows[b].add(a); cols[a].add(b)\n'
        '    rows={k:sorted(v) for k,v in rows.items()}; cols={k:sorted(v) for k,v in cols.items()}\n'
        '    def subset(a,lo,hi): return a[bisect_left(a,lo):bisect_right(a,hi)]\n'
        '    faces=[]\n'
        '    for x,y,X,Y in leaves:\n'
        '        a=y*pitch+x; b=y*pitch+X; c=Y*pitch+X; d=Y*pitch+x\n'
        '        if X-x==Y-y==1:\n'
        '            faces.extend(((a,b,c),(a,c,d))); continue\n'
        '        perimeter=([y*pitch+i for i in subset(rows[y],x,X)[:-1]]+\n'
        '                   [j*pitch+X for j in subset(cols[X],y,Y)[:-1]]+\n'
        '                   [Y*pitch+i for i in subset(rows[Y],x,X)[:0:-1]]+\n'
        '                   [j*pitch+x for j in subset(cols[x],y,Y)[:0:-1]])\n'
        '        center=((y+Y)//2)*pitch+(x+X)//2\n'
        '        faces.extend((center,a,b) for a,b in zip(perimeter,perimeter[1:]+perimeter[:1]))\n'
        '    return np.asarray(faces,dtype=np.int64).reshape(-1,3)\n'
        '\n'
        'def mesh_snow(z,angle,valid,score,depth,dx,dy,max_slope,adaptive=None):\n'
        '    ny,nx=z.shape; ids=np.arange(nx*ny).reshape(z.shape)\n'
        '    a,b,c,d=ids[:-1,:-1],ids[:-1,1:],ids[1:,1:],ids[1:,:-1]\n'
        '    cells=valid[:-1,:-1]&valid[:-1,1:]&valid[1:,1:]&valid[1:,:-1]\n'
        '    zz=z.ravel(); ss=score.ravel()\n'
        '    for i,j,length in [(a,b,dx),(b,c,dy),(c,d,dx),(d,a,dy),(a,c,math.hypot(dx,dy))]:\n'
        "        with np.errstate(invalid='ignore'):\n"
        '            cells &= np.abs(zz[i]-zz[j])<=length*np.tan(np.radians(max_slope))+.008\n'
        '    while min(cells.shape)>1:\n'
        '        tl,tr,bl,br=cells[:-1,:-1],cells[:-1,1:],cells[1:,:-1],cells[1:,1:]\n'
        '        p=tl&br&~tr&~bl; q=tr&bl&~tl&~br\n'
        '        if not (p.any() or q.any()): break\n'
        '        cells[1:,1:][p]=False; cells[1:,:-1][q]=False\n'
        '    f=adaptive_faces(cells,adaptive) if adaptive is not None else np.concatenate([np.stack([a,b,c],-1)[cells],np.stack([a,c,d],-1)[cells]])\n'
        "    if not len(f): raise ValueError('Поверхня надто вузька або крок завеликий. Збільште деталізацію.')\n"
        '    # Marching triangles: shared interpolated vertices at the snow/roof boundary.\n'
        '    pos=ss[f]>0; num=pos.sum(1); allf=[f[num==3]]; cut_edges=[]; pending=[]\n'
        '    for count in (1,2):\n'
        '        g=f[num==count]; flags=pos[num==count]\n'
        '        if not len(g): continue\n'
        '        pivot=np.argmax(flags if count==1 else ~flags,axis=1)\n'
        '        g=g[np.arange(len(g))[:,None],(pivot[:,None]+np.arange(3))%3]\n'
        '        if count==1: e=np.stack([g[:,[0,1]],g[:,[0,2]]],axis=1)\n'
        '        else: e=np.stack([g[:,[0,1]],g[:,[0,2]]],axis=1)\n'
        '        cut_edges.append(e.reshape(-1,2)); pending.append((count,g))\n'
        '    used=np.flatnonzero(valid.ravel()); mapping=np.full(nx*ny,-1,dtype=np.int64); mapping[used]=np.arange(len(used))\n'
        '    y,x=np.divmod(used,nx); base=np.column_stack([x*dx,y*dy,zz[used]])\n'
        '    dd=depth.ravel()[used]; k=len(base)\n'
        '    allf=[mapping[allf[0]]]\n'
        '    if cut_edges:\n'
        '        ed,inv=np.unique(np.sort(np.concatenate(cut_edges),axis=1),axis=0,return_inverse=True)\n'
        '        u,v=ed.T; t=np.clip(ss[u]/(ss[u]-ss[v]),1e-5,1-1e-5)\n'
        '        coords=base[mapping[u]]*(1-t[:,None])+base[mapping[v]]*t[:,None]\n'
        '        base=np.vstack([base,coords]); dd=np.r_[dd,np.full(len(ed),.002)]\n'
        '        offset=0\n'
        '        for count,g in pending:\n'
        '            e=inv[offset:offset+2*len(g)].reshape(-1,2)+k; offset+=2*len(g)\n'
        '            x,y=e.T; g=mapping[g]\n'
        '            if count==1: allf.append(np.column_stack([g[:,0],x,y]))\n'
        '            else: allf.extend([np.column_stack([x,g[:,1],g[:,2]]),np.column_stack([x,g[:,2],y])])\n'
        '    f=np.concatenate(allf)\n'
        "    if not len(f): raise ValueError('Сніг не утримується за цих параметрів. Збільште покриття або зменште вплив нахилу.')\n"
        '    used,local=np.unique(f,return_inverse=True); f=local.reshape(-1,3); base=base[used]; dd=dd[used]; k=len(base)\n'
        '    top=base.copy(); top[:,2]+=dd; base[:,2]-=.001\n'
        '    e=np.concatenate([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]]); _,ix,ec=np.unique(np.sort(e,axis=1),axis=0,return_index=True,return_counts=True)\n'
        '    p,q=e[ix[ec==1]].T\n'
        '    side=np.concatenate([np.column_stack([p,q,q+k]),np.column_stack([p,q+k,p+k])])\n'
        '    mesh=trimesh.Trimesh(vertices=np.vstack([base,top]),faces=np.concatenate([f+k,f[:,::-1],side]),process=False)\n'
        "    if not mesh.is_watertight or not mesh.is_winding_consistent: raise ValueError('Не вдалося замкнути геометрію. Змініть деталізацію або Seed.')\n"
        '    return mesh,float(np.sum(trimesh.triangles.area(mesh.triangles[:len(f)])))\n'
        '\n'
        'def export_3dm(mesh,path):\n'
        '    try: import rhino3dm as r\n'
        "    except ImportError: raise ValueError('Для 3DM встановіть бібліотеку: py -m pip install rhino3dm')\n"
        '    model=r.File3dm(); model.Settings.ModelUnitSystem=r.UnitSystem.Meters\n'
        '    rm=r.Mesh()\n'
        '    for x,y,z in mesh.vertices: rm.Vertices.Add(float(x),float(y),float(z))\n'
        '    for a,b,c in mesh.faces: rm.Faces.AddFace(int(a),int(b),int(c))\n'
        '    rm.Normals.ComputeNormals(); rm.Compact()\n'
        "    if not rm.IsValid: raise ValueError('Некоректна сітка 3DM.')\n"
        '    model.Objects.AddMesh(rm)\n'
        "    if not model.Write(str(path),5): raise OSError('Помилка запису 3DM.')\n"
        "    if r.File3dm.Read(str(path)) is None: raise OSError('Помилка перевірки 3DM.')\n"
        '\n'
        "OUTPUT_FORMATS = ('stl', '3dm', '3ds', 'obj')\n"
        "OUTPUT_FILTERS = [('STL', '*.stl'), ('Rhino 3DM', '*.3dm'), ('3D Studio', '*.3ds'), ('Wavefront OBJ', '*.obj')]\n"
        '\n'
        'def export_obj(mesh, path):\n'
        '    # OBJ has no built-in units/up-axis metadata. Physical metres, Z-up.\n'
        "    with open(path, 'w', encoding='ascii', newline='\\n') as out:\n"
        "        out.write('# Terrace Snow Generator 1.0 | metres | Z-up\\no Snow\\n')\n"
        "        np.savetxt(out, mesh.vertices, fmt='v %.10g %.10g %.10g')\n"
        "        np.savetxt(out, mesh.vertex_normals, fmt='vn %.8g %.8g %.8g')\n"
        "        out.write('s 1\\n')\n"
        '        ids = mesh.faces + 1\n'
        "        np.savetxt(out, np.repeat(ids, 2, axis=1), fmt='f %d//%d %d//%d %d//%d')\n"
        '\n'
        'def export_3ds(mesh, path):\n'
        '    import struct\n'
        '    def chunk(tag, payload):\n'
        "        return struct.pack('<HI', tag, len(payload)+6) + payload\n"
        "    def pack_u16(n): return struct.pack('<H', n)\n"
        "    def pack_u32(n): return struct.pack('<I', n)\n"
        "    def pack_f32(n): return struct.pack('<f', n)\n"
        "    def name(s): return s.encode('ascii') + b'\\0'\n"
        '    # 3DS counts and indices are unsigned 16-bit. Split larger meshes.\n'
        "    vertices = np.asarray(mesh.vertices, dtype='<f4')\n"
        '    faces = np.asarray(mesh.faces, dtype=np.int64)\n'
        "    if not np.isfinite(vertices).all(): raise ValueError('Координати поза діапазоном 3DS.')\n"
        '    if len(vertices)<=65535 and len(faces)<=65535:\n'
        '        parts = [faces]\n'
        '    else:\n'
        '        # At most 60,000 distinct vertices for 20,000 triangles.\n'
        '        parts = [faces[i:i+20000] for i in range(0,len(faces),20000)]\n'
        '    objects=[]\n'
        '    for i,part in enumerate(parts):\n'
        '        used, inverse = np.unique(part, return_inverse=True)\n'
        "        local = inverse.reshape(-1,3).astype('<u2')\n"
        '        v = vertices[used]\n'
        '        # Face flags 7 = all three edges visible; group 1 = smooth shading.\n'
        "        face_data = np.column_stack([local, np.full(len(local),7,dtype='<u2')]).astype('<u2')\n"
        "        smoothing = chunk(0x4150, np.ones(len(local), dtype='<u4').tobytes())\n"
        "        material_group = chunk(0x4130, name('Snow') + pack_u16(len(local)) + np.arange(len(local),dtype='<u2').tobytes())\n"
        '        points = chunk(0x4110, pack_u16(len(v)) + v.tobytes())\n'
        '        polygons = chunk(0x4120, pack_u16(len(local)) + face_data.tobytes() + material_group + smoothing)\n'
        "        matrix = chunk(0x4160, struct.pack('<12f',1,0,0,0,1,0,0,0,1,0,0,0))\n"
        "        objects.append(chunk(0x4000, name(f'Snow{i+1:05d}') + chunk(0x4100, points+polygons+matrix)))\n"
        '    diffuse = chunk(0xA020, chunk(0x0011, bytes([245,248,255])))\n'
        "    material = chunk(0xAFFF, chunk(0xA000,name('Snow')) + diffuse)\n"
        '    # One coordinate unit is one metre, i.e. 39.3700787 inches.\n'
        "    editor = chunk(0x3D3D, chunk(0x3D3E,pack_u32(3)) + chunk(0x0100,pack_f32(1/0.0254)) + material + b''.join(objects))\n"
        '    data = chunk(0x4D4D, chunk(0x0002,pack_u32(3)) + editor)\n'
        '    Path(path).write_bytes(data)\n'
        '    return len(parts)\n'
        '\n'
        '\n'
        '\n'
        '\n'
        '# The raster is a top-down visibility map. Height-connected regions separate\n'
        '# individual treads from the platform without mistaking a small drainage fall\n'
        '# for a step. All parameters below are in metres or millimetres as labelled.\n'
        'from scipy.sparse import coo_matrix\n'
        'from scipy.sparse.csgraph import connected_components\n'
        'from scipy.ndimage import find_objects\n'
        '\n'
        "MODES={'Неочищена тераса':'natural','Частково очищена тераса':'partial','Ганок / сходи — очищений прохід':'porch'}\n"
        "SIDES={'Авто (приблизно)':'auto','Без фасаду':'none','X мінімум':'xmin','X максимум':'xmax','Y мінімум':'ymin','Y максимум':'ymax'}\n"
        '\n'
        "def prepare(source,units='auto',up='+Z',actual_size=None):\n"
        '    tri=load_triangles(source)\n'
        "    if up not in AXES or units not in ('auto',*UNIT_FACTORS): raise ValueError('Перевірте одиниці та вісь.')\n"
        '    factor,chosen=scale_factor(tri,units,actual_size)\n'
        '    transform=axis_matrix(up); tri=(tri@transform)*factor\n'
        '    origin=tri.min(axis=(0,1)); tri-=origin; span=tri.max(axis=(0,1))\n'
        "    if min(span[:2])<.05 or max(span[:2])>150: raise ValueError('Неправдоподібний габарит тераси. Вкажіть реальний найбільший габарит у метрах.')\n"
        '    return tri,span,origin,transform,factor,chosen\n'
        '\n'
        'def regions(z,valid,dx,dy):\n'
        '    ids=np.full(z.shape,-1,dtype=np.int64); ids[valid]=np.arange(valid.sum())\n'
        '    aa=[];bb=[]\n'
        '    for a,b,za,zb,step in [(ids[:,:-1],ids[:,1:],z[:,:-1],z[:,1:],dx),(ids[:-1],ids[1:],z[:-1],z[1:],dy)]:\n'
        "        with np.errstate(invalid='ignore'):\n"
        '            keep=(a>=0)&(b>=0)&(np.abs(za-zb)<=.004+step*np.tan(np.radians(12)))\n'
        '        aa.append(a[keep]);bb.append(b[keep])\n'
        '    a=np.concatenate(aa);b=np.concatenate(bb); n=int(valid.sum())\n'
        '    _,comp=connected_components(coo_matrix((np.ones(len(a),dtype=np.int8),(a,b)),shape=(n,n)).tocsr(),directed=False)\n'
        '    labs=np.zeros(z.shape,np.int32);labs[valid]=comp+1\n'
        '    info=[]\n'
        '    for i,sl in enumerate(find_objects(labs),1):\n'
        '        if sl is None: continue\n'
        '        m=labs[sl]==i; count=int(m.sum())\n'
        '        if count<4: continue\n'
        '        yy,xx=np.nonzero(m); vals=z[sl][m]\n'
        '        dist=distance_transform_edt(np.pad(m,1),sampling=(dy,dx))[1:-1,1:-1]\n'
        '        info.append(dict(id=i,sl=sl,n=count,h=float(np.median(vals)),cx=float((xx.mean()+sl[1].start)*dx),cy=float((yy.mean()+sl[0].start)*dy),radius=float(dist.max())))\n'
        "    if not info: raise ValueError('Не знайдено горизонтальних майданчиків. Перевірте вісь та деталізацію.')\n"
        "    main=max(info,key=lambda r:r['n']); steps=[r for r in info if r is not main and main['h']-r['h']>.045 and (r['radius']<=.55 or r['n']<main['n']*.22)]\n"
        '    return labs,info,main,steps\n'
        '\n'
        'def choose_side(side,span,main,steps):\n'
        "    if side!='auto': return side\n"
        '    if steps:\n'
        "        v=np.array([[r['cx']-main['cx'],r['cy']-main['cy']] for r in steps]).mean(axis=0)\n"
        '        # The facade is assumed opposite the descent from the platform.\n'
        '        if np.linalg.norm(v)>.12:\n'
        "            return ('xmin' if v[0]>0 else 'xmax') if abs(v[0])>abs(v[1]) else ('ymin' if v[1]>0 else 'ymax')\n"
        "    return 'ymin' if span[0]>=span[1] else 'xmin'\n"
        '\n'
        "def fields(tri,span,s,mode='partial',facade='auto',thickness=50,clearing=65,waves=80,patch_size=.8,bank_height=80,bank_width=.35,wall_reduction=80,wall_radius=.40,corner_height=50,step_thickness=30,pass_width=.9,pass_pos=50,uneven=35,seed=42):\n"
        '    z,ang,_,dx,dy=raster(tri,s); valid=np.isfinite(z)&(ang<=12)\n'
        "    if not valid.any(): raise ValueError('Не знайдено поверхні з нахилом до 12°. Перевірте вісь вгору.')\n"
        '    labs,info,main,steps=regions(z,valid,dx,dy)\n'
        "    valid &= np.isin(labs,[r['id'] for r in info])\n"
        '    side=choose_side(facade,span,main,steps)\n'
        '    Y,X=np.indices(z.shape,dtype=float); X*=dx; Y*=dy\n'
        '    yy,xx=np.nonzero(valid); xmin,xmax=xx.min()*dx,xx.max()*dx; ymin,ymax=yy.min()*dy,yy.max()*dy\n'
        "    if side=='xmin': wall=X-xmin; transverse=Y; low,high=ymin,ymax\n"
        "    elif side=='xmax': wall=xmax-X; transverse=Y; low,high=ymin,ymax\n"
        "    elif side=='ymax': wall=ymax-Y; transverse=X; low,high=xmin,xmax\n"
        '    else: wall=Y-ymin; transverse=X; low,high=xmin,xmax\n'
        "    if side=='none': wall=np.full_like(z,1e6)\n"
        '    center=low+(high-low)*pass_pos/100\n'
        '    rng=np.random.default_rng(seed)\n'
        '    def noise(wavelength):\n'
        "        a=gaussian_filter(rng.standard_normal(z.shape),sigma=(max(.65,wavelength/dy/3),max(.65,wavelength/dx/3)),mode='reflect')\n"
        '        a=(a-a[valid].mean())/max(a[valid].std(),1e-9)\n'
        '        return np.clip(a,-2.5,2.5)\n'
        '    patch=noise(patch_size); fine=noise(max(.08,patch_size*.24)); broad=noise(max(.4,patch_size*1.5))\n'
        '    score=np.full_like(z,-10.); depth=np.full_like(z,.002); distance=np.zeros_like(z); step_mask=np.zeros_like(valid)\n'
        "    step_ids={r['id'] for r in steps}\n"
        '    wall_factor=1-wall_reduction/100*np.exp(-np.maximum(wall,0)/max(.05,wall_radius))\n'
        '    for r in info:\n'
        "        sl=r['sl']; m=labs[sl]==r['id']; d=distance_transform_edt(np.pad(m,1),sampling=(dy,dx))[1:-1,1:-1]; d=np.maximum(0,d-.5*min(dx,dy)); distance[sl][m]=d[m]\n"
        "        isstep=r['id'] in step_ids; step_mask[sl][m]=isstep\n"
        '        # Gentle, broad fields; irregular melt/clearing fronts favor exposed edges.\n'
        '        edge=np.exp(-d/max(.06,bank_width)); free=wall_factor[sl]\n'
        '        field=(.25+1.1*waves/100)*patch[sl]+.20*waves/100*fine[sl]+2.5*edge*free-2*(1-free)\n'
        "        if mode=='porch':\n"
        '            wobble=.18*waves/100*broad[sl]\n'
        '            corridor=np.abs(transverse[sl]-center-wobble)\n'
        '            # Explicitly prefer the sides of the chosen passage.\n'
        '            field+=4*np.tanh((corridor-pass_width/2)/max(.05,patch_size*.18))\n'
        "        fraction=1.0 if mode=='natural' else 1-clearing/100\n"
        '        if fraction>=.9999: sc=np.ones_like(d)\n'
        '        elif fraction<=.0001: sc=np.full_like(d,-1.)\n'
        '        else:\n'
        '            cut=np.quantile(field[m],1-fraction); sc=field-cut\n'
        '            sc[np.abs(sc)<1e-8]=1e-8\n'
        "            if mode=='porch':\n"
        '                # Keep the central passage clear, but allow occasional thin remnants.\n'
        '                inner=corridor<max(.05,pass_width*.30)\n'
        '                sc[inner]-=1.6\n'
        '        score[sl][m]=sc[m]\n'
        '        base=(step_thickness if isstep else thickness)/1000\n'
        '        # Bank peak is slightly inside the edge, rather than a vertical wall.\n'
        '        bank=np.exp(-((d-bank_width*.30)/max(.05,bank_width*.55))**2)\n'
        '        # Corner drifts use distances to adjacent bounds of each surface.\n'
        '        yl,xl=np.nonzero(m); xxloc=np.arange(m.shape[1])[None,:]*dx; yyloc=np.arange(m.shape[0])[:,None]*dy\n'
        '        xedge=np.minimum(np.abs(xxloc-xl.min()*dx),np.abs(xxloc-xl.max()*dx)); yedge=np.minimum(np.abs(yyloc-yl.min()*dy),np.abs(yyloc-yl.max()*dy))\n'
        '        corners=np.exp(-(xedge*xedge+yedge*yedge)/max(.05,bank_width*1.25)**2)\n'
        '        variation=np.clip(1+uneven/100*(.22*patch[sl]+.13*fine[sl]),.4,1.65)\n'
        '        h=(base*variation+bank_height/1000*bank*np.clip(1+.30*broad[sl],.45,1.5)*(0.35 if isstep else 1)+corner_height/1000*corners*(.3 if isstep else 1))*free\n'
        '        if isstep:\n'
        "            gaps=[q['h']-r['h'] for q in info if .045<q['h']-r['h']<.5]\n"
        '            if gaps: h=np.minimum(h,.78*min(gaps))\n'
        '        # Taper each patch boundary. At slab boundaries keep modest rounding.\n'
        '        positive=m&(sc>0); dp=distance_transform_edt(np.pad(positive,1),sampling=(dy,dx))[1:-1,1:-1]\n'
        '        taper=np.clip(dp/max(.075,min(.22,patch_size*.22)),.08,1); taper=taper*taper*(3-2*taper)\n'
        '        depth[sl][m]=np.maximum(.0015,(h*taper)[m])\n'
        "    pos=valid&(score>0); stats={'regions':len(info),'steps':len(steps),'facade':side,'coverage':float(100*pos.sum()/valid.sum()),'max_mm':float(depth[pos].max()*1000) if pos.any() else 0.,'area_m2':float(valid.sum()*dx*dy)}\n"
        '    return z,ang,valid,score,depth,dx,dy,distance,step_mask,stats\n'
        '\n'
        "def generate(source,dest,units='auto',up='+Z',actual_size=None,mode='partial',facade='auto',detail=75,optimize=55,budget=30000,**kwargs):\n"
        '    source,dest=Path(source),Path(dest)\n'
        "    if source.suffix.lower()!='.stl' or dest.suffix.lower().lstrip('.') not in OUTPUT_FORMATS or source.resolve()==dest.resolve(): raise ValueError('Вхід STL, вихід окремий STL, OBJ, 3DS або 3DM.')\n"
        "    if mode not in MODES.values() or facade not in SIDES.values() or not 0<=detail<=100 or not 0<=optimize<=95 or not 500<=budget<=2000000: raise ValueError('Перевірте режим, деталізацію та ліміт.')\n"
        '    tri,span,origin,transform,factor,chosen=prepare(source,units,up,actual_size)\n'
        '    nominal=.15*(.025/.15)**(detail/100)\n'
        '    s=max(nominal,math.sqrt(span[0]*span[1]/550000))\n'
        '    first=None; mesh=None\n'
        '    for attempt in range(9):\n'
        '        f=fields(tri,span,s,mode=mode,facade=facade,**kwargs)\n'
        '        z,ang,valid,score,depth,dx,dy,dist,steps,stats=f\n'
        "        if not (valid&(score>0)).any(): raise ValueError('Усе очищено. Зменште відсоток очищення.')\n"
        '        pos=score>0\n'
        "        near=(dist<max(.12,kwargs.get('bank_width',.35)*1.3))|steps\n"
        '        # Keep patches, step edges, and drifts fine; coarsen only smooth interiors.\n'
        '        ref=near[:-1,:-1]|near[1:,:-1]|near[:-1,1:]|near[1:,1:]\n'
        '        ref|=(pos[:-1,:-1]!=pos[1:,1:])|(pos[1:,:-1]!=pos[:-1,1:])|(pos[:-1,:-1]!=pos[1:,:-1])|(pos[:-1,:-1]!=pos[:-1,1:])\n'
        '        coarse=max(1,int(round((1+optimize/100*5))))\n'
        '        try:\n'
        '            m,_=mesh_snow(z,ang,valid,score,depth,dx,dy,12,adaptive=(ref,1,coarse) if coarse>1 else None)\n'
        '        except ValueError as e:\n'
        '            if attempt==0: raise\n'
        '            break\n'
        '        if first is None: first=len(m.faces)\n'
        '        if len(m.faces)<=budget: mesh=m; break\n'
        '        # Optional decimator, accepted only for a closed mesh of similar volume.\n'
        '        if optimize>0:\n'
        '            try:\n'
        '                reduced=m.simplify_quadric_decimation(face_count=budget)\n'
        '                if len(reduced.faces)<=budget and reduced.is_watertight and reduced.is_winding_consistent and .93<=reduced.volume/m.volume<=1.07:\n'
        '                    mesh=reduced; break\n'
        '            except (ImportError,AttributeError,TypeError,RuntimeError,ValueError): pass\n'
        '        s*=max(1.12,math.sqrt(len(m.faces)/budget)*1.04)\n'
        '        if s>.10: break\n'
        "    if mesh is None: raise ValueError(f'Ліміт {budget:,} занадто малий для збереження сходинок і проталин. Збільште його або зменште деталізацію.')\n"
        "    if not mesh.is_watertight or not mesh.is_winding_consistent or mesh.volume<=0: raise ValueError('Некоректна замкнена сітка.')\n"
        '    mesh.vertices+=origin\n'
        '    suffix=dest.suffix.lower()\n'
        "    if suffix=='.3ds': export_3ds(mesh,dest)\n"
        "    elif suffix=='.obj': export_obj(mesh,dest)\n"
        "    elif suffix=='.3dm': export_3dm(mesh,dest)\n"
        "    else: mesh.vertices=mesh.vertices@transform.T/factor; mesh.export(dest,file_type='stl')\n"
        '    return dict(**stats,before=first,triangles=len(mesh.faces),step_mm=max(dx,dy)*1000,watertight=mesh.is_watertight,units=chosen,span=span.tolist(),output=str(dest))\n'
        '\n'
        '\n'
    ),
    'garden': (
        '"""Site Snow Generator 1.2 | Archicad 25 | Python 3.10+\n'
        'py -m pip install numpy scipy trimesh\n'
        'Optional: fast-simplification, rhino3dm. Launch with no arguments for GUI.\n'
        '"""\n'
        'import argparse, math\n'
        'from pathlib import Path\n'
        'import numpy as np\n'
        'import trimesh\n'
        'from scipy.ndimage import gaussian_filter, distance_transform_edt, binary_fill_holes, label\n'
        '\n'
        "UNIT_FACTORS={'km (STL ×1000)':1000.,'m':1.0,'cm':0.01,'mm':0.001,'ft':0.3048,'in':0.0254}\n"
        "AXES={'+Z':(2,1),'-Z':(2,-1),'+Y':(1,1),'-Y':(1,-1),'+X':(0,1),'-X':(0,-1)}\n"
        '\n'
        'def load_triangles(source):\n'
        '    mesh=trimesh.load_mesh(source,process=False)\n'
        '    if not isinstance(mesh,trimesh.Trimesh) or not len(mesh.faces):\n'
        "        raise ValueError('STL не містить трикутників.')\n"
        '    tri=np.array(mesh.triangles,dtype=float,copy=True)\n'
        "    if not np.isfinite(tri).all(): raise ValueError('STL містить некоректні координати.')\n"
        '    return tri\n'
        '\n'
        'def resolve_units(tri,units):\n'
        "    if units!='auto': return units\n"
        '    span=float(np.ptp(tri.reshape(-1,3),axis=0).max())\n'
        "    return 'km (STL ×1000)' if .002<=span<.2 else 'mm' if span>=1000 else 'cm' if span>=100 else 'm'\n"
        '\n'
        'def axis_matrix(axis):\n'
        '    i,sign=AXES[axis]\n'
        '    up=np.eye(3)[i]*sign\n'
        '    x=np.eye(3)[0 if i!=0 else 1]\n'
        '    y=np.cross(up,x)\n'
        '    return np.column_stack((x,y,up))\n'
        '\n'
        'def scale_factor(tri, units, actual_size=None):\n'
        '    raw_span=float(np.ptp(tri.reshape(-1,3),axis=0).max())\n'
        '    if not np.isfinite(raw_span) or raw_span<=0:\n'
        "        raise ValueError('Некоректні габарити STL.')\n"
        '    if actual_size is not None:\n'
        '        if not np.isfinite(actual_size) or actual_size<=0:\n'
        "            raise ValueError('Реальний найбільший габарит має бути додатним (у метрах).')\n"
        '        factor=actual_size/raw_span\n'
        "        return factor, f'1 STL = {factor:.8g} м (за реальним габаритом)'\n"
        '    chosen=resolve_units(tri,units)\n'
        '    return UNIT_FACTORS[chosen], chosen\n'
        '\n'
        '\n'
        'def raster(triangles,s,bounds=None):\n'
        '    hi=triangles.max(axis=(0,1)) if bounds is None else bounds; nx,ny=np.maximum(2,np.ceil(hi[:2]/s).astype(int)+1)\n'
        "    if nx*ny>3_000_000: raise ValueError('Сітка надто велика. Зменште деталізацію.')\n"
        '    # Fit the grid to actual bounds, including both extreme edges.\n'
        '    dx,dy=hi[:2]/np.array([nx-1,ny-1]); dx=max(dx,1e-12); dy=max(dy,1e-12)\n'
        '    z=np.full((ny,nx),-np.inf); angle=np.full_like(z,90.); direction=np.zeros_like(z)\n'
        '    for a,b,c in triangles:\n'
        '        ab,ac=b-a,c-a; n=np.cross(ab,ac); det=n[2]\n'
        '        if abs(det)<1e-14: continue\n'
        '        ang=np.degrees(np.arctan2(np.hypot(*n[:2]),abs(det)))\n'
        '        az=np.arctan2(n[1]/det,n[0]/det) # downhill direction\n'
        '        x0,y0=np.maximum(0,np.ceil(np.min([a,b,c],axis=0)[:2]/[dx,dy]-1e-7).astype(int))\n'
        '        x1,y1=np.minimum([nx-1,ny-1],np.floor(np.max([a,b,c],axis=0)[:2]/[dx,dy]+1e-7).astype(int))\n'
        '        if x0>x1 or y0>y1: continue\n'
        '        xx=np.arange(x0,x1+1)[None,:]*dx-a[0]; yy=np.arange(y0,y1+1)[:,None]*dy-a[1]\n'
        '        u=(xx*ac[1]-yy*ac[0])/det; v=(ab[0]*yy-ab[1]*xx)/det\n'
        '        h=a[2]+u*ab[2]+v*ac[2]; sl=np.s_[y0:y1+1,x0:x1+1]\n'
        '        r=z[sl]; aa=angle[sl]; dd=direction[sl]\n'
        '        inside=(u>=-1e-7)&(v>=-1e-7)&(u+v<=1+1e-7)\n'
        '        use=inside&((h>r+1e-8)|((np.abs(h-r)<=1e-8)&(ang<aa)))\n'
        '        r[use]=h[use]; aa[use]=ang; dd[use]=az\n'
        '    return z,angle,direction,dx,dy\n'
        '\n'
        'def adaptive_faces(cells, settings):\n'
        '    """Conforming quadtree-like partition; all shared edge vertices are stitched."""\n'
        '    from collections import defaultdict\n'
        '    from bisect import bisect_left,bisect_right\n'
        '    refine, fine, coarse=settings\n'
        '    ny,nx=cells.shape; pitch=nx+1\n'
        '    def integral(a):\n'
        '        return np.pad(a.astype(np.int32).cumsum(0,dtype=np.int32).cumsum(1,dtype=np.int32),((1,0),(1,0)))\n'
        '    ci=integral(cells); ri=integral(refine)\n'
        '    def count(a,x,y,X,Y): return int(a[Y,X]-a[y,X]-a[Y,x]+a[y,x])\n'
        '    leaves=[]\n'
        '    def visit(x,y,X,Y):\n'
        '        w,h=X-x,Y-y; n=count(ci,x,y,X,Y)\n'
        '        if not n: return\n'
        '        limit=fine if count(ri,x,y,X,Y) else coarse\n'
        '        if n==w*h and ((w==h==1) or (min(w,h)>=2 and max(w,h)<=limit)):\n'
        '            leaves.append((x,y,X,Y)); return\n'
        '        if w>=h and w>1:\n'
        '            mid=(x+X)//2; visit(x,y,mid,Y); visit(mid,y,X,Y)\n'
        '        elif h>1:\n'
        '            mid=(y+Y)//2; visit(x,y,X,mid); visit(x,mid,X,Y)\n'
        '        else: leaves.append((x,y,X,Y))\n'
        '    visit(0,0,nx,ny)\n'
        '    rows=defaultdict(set); cols=defaultdict(set)\n'
        '    for x,y,X,Y in leaves:\n'
        '        for a,b in ((x,y),(X,y),(X,Y),(x,Y)):\n'
        '            rows[b].add(a); cols[a].add(b)\n'
        '    rows={k:sorted(v) for k,v in rows.items()}; cols={k:sorted(v) for k,v in cols.items()}\n'
        '    def subset(a,lo,hi): return a[bisect_left(a,lo):bisect_right(a,hi)]\n'
        '    faces=[]\n'
        '    for x,y,X,Y in leaves:\n'
        '        a=y*pitch+x; b=y*pitch+X; c=Y*pitch+X; d=Y*pitch+x\n'
        '        if X-x==Y-y==1:\n'
        '            faces.extend(((a,b,c),(a,c,d))); continue\n'
        '        perimeter=([y*pitch+i for i in subset(rows[y],x,X)[:-1]]+\n'
        '                   [j*pitch+X for j in subset(cols[X],y,Y)[:-1]]+\n'
        '                   [Y*pitch+i for i in subset(rows[Y],x,X)[:0:-1]]+\n'
        '                   [j*pitch+x for j in subset(cols[x],y,Y)[:0:-1]])\n'
        '        center=((y+Y)//2)*pitch+(x+X)//2\n'
        '        faces.extend((center,a,b) for a,b in zip(perimeter,perimeter[1:]+perimeter[:1]))\n'
        '    return np.asarray(faces,dtype=np.int64).reshape(-1,3)\n'
        '\n'
        'def mesh_snow(z,angle,valid,score,depth,dx,dy,max_slope,adaptive=None):\n'
        '    ny,nx=z.shape; ids=np.arange(nx*ny).reshape(z.shape)\n'
        '    a,b,c,d=ids[:-1,:-1],ids[:-1,1:],ids[1:,1:],ids[1:,:-1]\n'
        '    cells=valid[:-1,:-1]&valid[:-1,1:]&valid[1:,1:]&valid[1:,:-1]\n'
        '    zz=z.ravel(); ss=score.ravel()\n'
        '    for i,j,length in [(a,b,dx),(b,c,dy),(c,d,dx),(d,a,dy),(a,c,math.hypot(dx,dy))]:\n'
        "        with np.errstate(invalid='ignore'):\n"
        '            cells &= np.abs(zz[i]-zz[j])<=length*np.tan(np.radians(max_slope))+.008\n'
        '    while min(cells.shape)>1:\n'
        '        tl,tr,bl,br=cells[:-1,:-1],cells[:-1,1:],cells[1:,:-1],cells[1:,1:]\n'
        '        p=tl&br&~tr&~bl; q=tr&bl&~tl&~br\n'
        '        if not (p.any() or q.any()): break\n'
        '        cells[1:,1:][p]=False; cells[1:,:-1][q]=False\n'
        '    f=adaptive_faces(cells,adaptive) if adaptive is not None else np.concatenate([np.stack([a,b,c],-1)[cells],np.stack([a,c,d],-1)[cells]])\n'
        "    if not len(f): raise ValueError('Поверхня надто вузька або крок завеликий. Збільште деталізацію.')\n"
        '    # Marching triangles: shared interpolated vertices at the snow/roof boundary.\n'
        '    pos=ss[f]>0; num=pos.sum(1); allf=[f[num==3]]; cut_edges=[]; pending=[]\n'
        '    for count in (1,2):\n'
        '        g=f[num==count]; flags=pos[num==count]\n'
        '        if not len(g): continue\n'
        '        pivot=np.argmax(flags if count==1 else ~flags,axis=1)\n'
        '        g=g[np.arange(len(g))[:,None],(pivot[:,None]+np.arange(3))%3]\n'
        '        if count==1: e=np.stack([g[:,[0,1]],g[:,[0,2]]],axis=1)\n'
        '        else: e=np.stack([g[:,[0,1]],g[:,[0,2]]],axis=1)\n'
        '        cut_edges.append(e.reshape(-1,2)); pending.append((count,g))\n'
        '    used=np.flatnonzero(valid.ravel()); mapping=np.full(nx*ny,-1,dtype=np.int64); mapping[used]=np.arange(len(used))\n'
        '    y,x=np.divmod(used,nx); base=np.column_stack([x*dx,y*dy,zz[used]])\n'
        '    dd=depth.ravel()[used]; k=len(base)\n'
        '    allf=[mapping[allf[0]]]\n'
        '    if cut_edges:\n'
        '        ed,inv=np.unique(np.sort(np.concatenate(cut_edges),axis=1),axis=0,return_inverse=True)\n'
        '        u,v=ed.T; t=np.clip(ss[u]/(ss[u]-ss[v]),1e-5,1-1e-5)\n'
        '        coords=base[mapping[u]]*(1-t[:,None])+base[mapping[v]]*t[:,None]\n'
        '        base=np.vstack([base,coords]); dd=np.r_[dd,np.full(len(ed),.002)]\n'
        '        offset=0\n'
        '        for count,g in pending:\n'
        '            e=inv[offset:offset+2*len(g)].reshape(-1,2)+k; offset+=2*len(g)\n'
        '            x,y=e.T; g=mapping[g]\n'
        '            if count==1: allf.append(np.column_stack([g[:,0],x,y]))\n'
        '            else: allf.extend([np.column_stack([x,g[:,1],g[:,2]]),np.column_stack([x,g[:,2],y])])\n'
        '    f=np.concatenate(allf)\n'
        "    if not len(f): raise ValueError('Сніг не утримується за цих параметрів. Збільште покриття або зменште вплив нахилу.')\n"
        '    used,local=np.unique(f,return_inverse=True); f=local.reshape(-1,3); base=base[used]; dd=dd[used]; k=len(base)\n'
        '    top=base.copy(); top[:,2]+=dd; base[:,2]-=.001\n'
        '    e=np.concatenate([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]]); _,ix,ec=np.unique(np.sort(e,axis=1),axis=0,return_index=True,return_counts=True)\n'
        '    p,q=e[ix[ec==1]].T\n'
        '    side=np.concatenate([np.column_stack([p,q,q+k]),np.column_stack([p,q+k,p+k])])\n'
        '    mesh=trimesh.Trimesh(vertices=np.vstack([base,top]),faces=np.concatenate([f+k,f[:,::-1],side]),process=False)\n'
        "    if not mesh.is_watertight or not mesh.is_winding_consistent: raise ValueError('Не вдалося замкнути геометрію. Змініть деталізацію або Seed.')\n"
        '    return mesh,float(np.sum(trimesh.triangles.area(mesh.triangles[:len(f)])))\n'
        '\n'
        'def export_3dm(mesh,path):\n'
        '    try: import rhino3dm as r\n'
        "    except ImportError: raise ValueError('Для 3DM встановіть бібліотеку: py -m pip install rhino3dm')\n"
        '    model=r.File3dm(); model.Settings.ModelUnitSystem=r.UnitSystem.Meters\n'
        '    rm=r.Mesh()\n'
        '    for x,y,z in mesh.vertices: rm.Vertices.Add(float(x),float(y),float(z))\n'
        '    for a,b,c in mesh.faces: rm.Faces.AddFace(int(a),int(b),int(c))\n'
        '    rm.Normals.ComputeNormals(); rm.Compact()\n'
        "    if not rm.IsValid: raise ValueError('Некоректна сітка 3DM.')\n"
        '    model.Objects.AddMesh(rm)\n'
        "    if not model.Write(str(path),5): raise OSError('Помилка запису 3DM.')\n"
        "    if r.File3dm.Read(str(path)) is None: raise OSError('Помилка перевірки 3DM.')\n"
        '\n'
        "OUTPUT_FORMATS = ('stl', '3dm', '3ds', 'obj')\n"
        "OUTPUT_FILTERS = [('STL', '*.stl'), ('Rhino 3DM', '*.3dm'), ('3D Studio', '*.3ds'), ('Wavefront OBJ', '*.obj')]\n"
        '\n'
        'def export_obj(mesh, path):\n'
        '    # OBJ has no built-in units/up-axis metadata. Physical metres, Z-up.\n'
        "    with open(path, 'w', encoding='ascii', newline='\\n') as out:\n"
        "        out.write('# Site Snow Generator 1.2 | metres | Z-up\\no Snow\\n')\n"
        "        np.savetxt(out, mesh.vertices, fmt='v %.10g %.10g %.10g')\n"
        "        np.savetxt(out, mesh.vertex_normals, fmt='vn %.8g %.8g %.8g')\n"
        "        out.write('s 1\\n')\n"
        '        ids = mesh.faces + 1\n'
        "        np.savetxt(out, np.repeat(ids, 2, axis=1), fmt='f %d//%d %d//%d %d//%d')\n"
        '\n'
        'def export_3ds(mesh, path):\n'
        '    import struct\n'
        '    def chunk(tag, payload):\n'
        "        return struct.pack('<HI', tag, len(payload)+6) + payload\n"
        "    def pack_u16(n): return struct.pack('<H', n)\n"
        "    def pack_u32(n): return struct.pack('<I', n)\n"
        "    def pack_f32(n): return struct.pack('<f', n)\n"
        "    def name(s): return s.encode('ascii') + b'\\0'\n"
        '    # 3DS counts and indices are unsigned 16-bit. Split larger meshes.\n'
        "    vertices = np.asarray(mesh.vertices, dtype='<f4')\n"
        '    faces = np.asarray(mesh.faces, dtype=np.int64)\n'
        "    if not np.isfinite(vertices).all(): raise ValueError('Координати поза діапазоном 3DS.')\n"
        '    if len(vertices)<=65535 and len(faces)<=65535:\n'
        '        parts = [faces]\n'
        '    else:\n'
        '        # At most 60,000 distinct vertices for 20,000 triangles.\n'
        '        parts = [faces[i:i+20000] for i in range(0,len(faces),20000)]\n'
        '    objects=[]\n'
        '    for i,part in enumerate(parts):\n'
        '        used, inverse = np.unique(part, return_inverse=True)\n'
        "        local = inverse.reshape(-1,3).astype('<u2')\n"
        '        v = vertices[used]\n'
        '        # Face flags 7 = all three edges visible; group 1 = smooth shading.\n'
        "        face_data = np.column_stack([local, np.full(len(local),7,dtype='<u2')]).astype('<u2')\n"
        "        smoothing = chunk(0x4150, np.ones(len(local), dtype='<u4').tobytes())\n"
        "        material_group = chunk(0x4130, name('Snow') + pack_u16(len(local)) + np.arange(len(local),dtype='<u2').tobytes())\n"
        '        points = chunk(0x4110, pack_u16(len(v)) + v.tobytes())\n'
        '        polygons = chunk(0x4120, pack_u16(len(local)) + face_data.tobytes() + material_group + smoothing)\n'
        "        matrix = chunk(0x4160, struct.pack('<12f',1,0,0,0,1,0,0,0,1,0,0,0))\n"
        "        objects.append(chunk(0x4000, name(f'Snow{i+1:05d}') + chunk(0x4100, points+polygons+matrix)))\n"
        '    diffuse = chunk(0xA020, chunk(0x0011, bytes([245,248,255])))\n'
        "    material = chunk(0xAFFF, chunk(0xA000,name('Snow')) + diffuse)\n"
        '    # One coordinate unit is one metre, i.e. 39.3700787 inches.\n'
        "    editor = chunk(0x3D3D, chunk(0x3D3E,pack_u32(3)) + chunk(0x0100,pack_f32(1/0.0254)) + material + b''.join(objects))\n"
        '    data = chunk(0x4D4D, chunk(0x0002,pack_u32(3)) + editor)\n'
        '    Path(path).write_bytes(data)\n'
        '    return len(parts)\n'
        '\n'
        '\n'
        '\n'
        'def classify_parts(tri, span, s):\n'
        '    """Heuristic only: broad connected terrain vs narrow separate paved pieces."""\n'
        '    mesh=trimesh.Trimesh(vertices=tri.reshape(-1,3),faces=np.arange(tri.size//3).reshape(-1,3),process=False)\n'
        '    mesh.merge_vertices(digits_vertex=6)\n'
        '    parts=list(mesh.split(only_watertight=False))\n'
        '    candidates=[]\n'
        '    for p in parts:\n'
        '        t=p.triangles\n'
        '        n=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]); proj=np.abs(n[:,2]).sum()*.5\n'
        '        if proj<.15: continue\n'
        '        # Test width of projected shape, not just bounding-box width (L/ring paths).\n'
        '        lo=t.min(axis=(0,1)); local=t-lo; ext=local.max(axis=(0,1))\n'
        '        if min(ext[:2])<.05: continue\n'
        '        step=max(.12,min(.35,s),math.sqrt(np.prod(ext[:2])/120000))\n'
        '        q,_,_,dx,dy=raster(local,step)\n'
        '        mask=np.isfinite(q); area=mask.sum()*dx*dy\n'
        '        if area<.15: continue\n'
        '        radius=distance_transform_edt(np.pad(mask,1),sampling=(dy,dx))[1:-1,1:-1]\n'
        '        width=float(2*np.quantile(radius[mask],.9))\n'
        '        candidates.append((area,width,p))\n'
        '    if not candidates: return np.empty((0,3,3)),len(parts),0\n'
        '    main=max(candidates,key=lambda c:c[0]*max(c[1],.1))\n'
        '    # Avoid treating the only component (or a second broad terrain piece) as pavement.\n'
        '    chosen=[p.triangles for area,width,p in candidates if p is not main[2] and width<=3.5 and (width<main[1]*.8 or area<main[0]*.2)]\n'
        '    return (np.concatenate(chosen) if chosen else np.empty((0,3,3))),len(parts),len(chosen)\n'
        '\n'
        '\n'
        "def prepare(source, paths=None, units='auto', up='+Z', actual_size=None, mode='auto'):\n"
        '    raw=load_triangles(source); factor,chosen=scale_factor(raw,units,actual_size)\n'
        '    transform=axis_matrix(up); tri=raw@transform*factor\n'
        '    origin=tri.min(axis=(0,1)); tri-=origin; span=tri.max(axis=(0,1))\n'
        "    if min(span[:2])<.25 or max(span[:2])>1500: raise ValueError('Некоректний масштаб. Вкажіть фактичний максимальний габарит ділянки (м).')\n"
        '    n_parts=n_paths=0\n'
        '    if paths:\n'
        '        pt=load_triangles(paths)@transform*factor-origin\n'
        '        # Separate files must share origin/scale. Do not independently rescale.\n'
        '        if np.any(pt.min(axis=(0,1))[:2]<-.1) or np.any(pt.max(axis=(0,1))[:2]>span[:2]+.1):\n'
        "            raise ValueError('STL доріжок виходить за межі ділянки. Експортуйте обидва файли з однаковими координатами та масштабом.')\n"
        '        n_paths=1\n'
        "    elif mode=='paths': pt=tri.copy(); n_paths=1\n"
        "    elif mode=='auto': pt,n_parts,n_paths=classify_parts(tri,span,.22)\n"
        '    else: pt=np.empty((0,3,3))\n'
        '    return tri,pt,span,origin,transform,factor,chosen,n_parts,n_paths\n'
        '\n'
        '\n'
        'def fields(tri,pt,span,s,thickness=120,uneven=35,clearing=100,edge_width=.28,bank_height=220,bank_width=.65,house_snow=10,house_radius=1.2,mounds=6,mound_height=180,mound_radius=1.1,seed=42,path_waves=80,path_patches=12,path_patch_size=.9):\n'
        '    if not (0<=path_waves<=100 and 0<=path_patches<=100 and .15<=path_patch_size<=5):\n'
        '        raise ValueError("Перевірте нерівність краю, залишки снігу та розмір плям.")\n'
        '    z,ang,_,dx,dy=raster(tri,s,span); valid=np.isfinite(z)&(ang<75)\n'
        "    if not valid.any(): raise ValueError('Немає верхніх поверхонь.')\n"
        '    paved=np.zeros_like(valid)\n'
        '    if len(pt):\n'
        '        pz,_,_,_,_=raster(pt,s,span)\n'
        '        # Paving can overlay terrain; explicit path STL can be slightly lower.\n'
        '        paved=valid&np.isfinite(pz)&(pz>=np.where(valid,z,0)-.12)\n'
        '    ground=valid&~paved\n'
        '    hole=binary_fill_holes(valid)&~valid\n'
        '    # Ignore tiny raster gaps, not building-sized holes.\n'
        '    lab,num=label(hole)\n'
        '    if num:\n'
        '        sizes=np.bincount(lab.ravel())*dx*dy; sizes[0]=0\n'
        '        hole=(sizes[lab]>=1.)&(lab>0)\n'
        '    rng=np.random.default_rng(seed)\n'
        '    # Stable physical-coordinate spectral noise (same appearance across LODs).\n'
        '    Y,X=np.indices(z.shape,dtype=float); X*=dx; Y*=dy\n'
        '    def noise(wavelength):\n'
        '        value=np.zeros_like(z)\n'
        '        for _ in range(9):\n'
        '            a=rng.uniform(0,2*np.pi); k=2*np.pi/wavelength*rng.uniform(.65,1.45)\n'
        '            value+=np.sin(k*(X*np.cos(a)+Y*np.sin(a))+rng.uniform(0,2*np.pi))\n'
        '        return value/np.sqrt(4.5)\n'
        '    broad=noise(2.2); fine=noise(.58); edge_noise=noise(1.4)\n'
        '    base=thickness/1000*np.clip(1+uneven/100*(.35*broad+.16*fine),.38,1.8)\n'
        '    depth=base.copy(); bank=np.zeros_like(z); piles=np.zeros_like(z)\n'
        '    # Distance from path boundaries. Exterior piles are on terrain, not in building hole.\n'
        '    if paved.any():\n'
        '        d_in=distance_transform_edt(np.pad(paved,1),sampling=(dy,dx))[1:-1,1:-1]\n'
        '        d_out=distance_transform_edt(~paved,sampling=(dy,dx))\n'
        '        # The snow boundary follows a continuous, irregular level set rather\n'
        '        # than a constant offset. All noise wavelengths are in physical metres.\n'
        '        strength=path_waves/100\n'
        '        wave= .90*edge_noise+.50*broad+.18*fine\n'
        '        offset=edge_width*np.clip(1+strength*1.7*wave,.02,3.4)\n'
        '        physical_d=np.maximum(0,d_in-.5*min(dx,dy))\n'
        '        # A smooth taper to zero at the wavy edge, with a feathered rim.\n'
        '        margin=offset-physical_d\n'
        '        fringe=np.clip(margin/np.maximum(.55*offset,.06),0,1)\n'
        '        fringe=fringe*fringe*(3-2*fringe)\n'
        '        # Coherent irregular remnants on the interior, even after full clearing\n'
        '        # if the user explicitly requests leftover patches. Not a uniform film.\n'
        '        patch_noise=noise(path_patch_size*1.6)+.27*noise(path_patch_size*.62)\n'
        '        residual_fraction=1-clearing/100\n'
        '        patch_fraction=np.clip(residual_fraction+(1-residual_fraction)*path_patches/100,0,1)\n'
        '        interior=paved&(margin<=0)\n'
        '        patch=np.zeros_like(z)\n'
        '        if patch_fraction>=.9999:\n'
        '            patch[paved]=1\n'
        '        elif patch_fraction>0 and interior.any():\n'
        '            cut=np.quantile(patch_noise[interior],1-patch_fraction)\n'
        '            patch=np.clip((patch_noise-cut)/.52,0,1)*paved\n'
        '            patch=patch*patch*(3-2*patch)\n'
        '        residual=base*patch*(.22+.78*residual_fraction)\n'
        '        depth[paved]=np.maximum(residual,base*fringe*(.72+.28*residual_fraction))[paved]\n'
        '        # Windrow with nonuniform height, width and a center offset beyond the path edge.\n'
        '        bw=np.clip(bank_width*(1+.18*edge_noise),bank_width*.55,bank_width*1.5)\n'
        '        bank=bank_height/1000*np.exp(-((d_out-.24*bw)/np.maximum(.55*bw,.03))**2)*np.clip(1+.35*broad+.20*edge_noise,.28,1.65)*ground\n'
        '        bank[d_out>2*bw]=0\n'
        '        depth+=bank\n'
        '    if hole.any():\n'
        '        d_house=distance_transform_edt(~hole,sampling=(dy,dx))\n'
        '        u=np.clip(d_house/max(house_radius,.001),0,1); u=u*u*(3-2*u)\n'
        '        attenuation=house_snow/100+(1-house_snow/100)*u\n'
        '    else: d_house=np.full_like(z,np.inf); attenuation=np.ones_like(z)\n'
        '    # Random soft drifts, centered on open ground away from walkways and the building.\n'
        '    outer=distance_transform_edt(np.pad(valid,1),sampling=(dy,dx))[1:-1,1:-1]\n'
        '    suitable=ground&(outer>mound_radius*.7)&(d_house>house_radius*.7)\n'
        '    if paved.any(): suitable &= d_out>bank_width*.7\n'
        '    indices=np.argwhere(suitable); count=0; centers=[]\n'
        '    if len(indices) and mounds and mound_height>0:\n'
        '        for j,i in indices[rng.permutation(len(indices))]:\n'
        '            x,y=X[j,i],Y[j,i]\n'
        '            if any((x-a)**2+(y-b)**2<(mound_radius*1.5)**2 for a,b in centers): continue\n'
        '            r=mound_radius*rng.uniform(.65,1.35); h=mound_height/1000*rng.uniform(.55,1.25)\n'
        '            a=rng.uniform(0,2*np.pi); U=(X-x)*np.cos(a)+(Y-y)*np.sin(a); V=-(X-x)*np.sin(a)+(Y-y)*np.cos(a)\n'
        '            piles+=h*np.exp(-((U/(r*1.3))**2+(V/(r*.72))**2)*1.5)*ground\n'
        '            centers.append((x,y)); count+=1\n'
        '            if count>=mounds: break\n'
        '    depth=(depth+piles)*attenuation\n'
        '    # Slight taper at site border; preserve real holes and never bridge invalid cells.\n'
        '    depth*=np.clip(outer/max(.12,max(dx,dy)),.25,1)\n'
        '    score=depth-.003; score[~valid]=-1; depth=np.maximum(.002,depth)\n'
        '    stats=dict(ground_m2=float(ground.sum()*dx*dy),paths_m2=float(paved.sum()*dx*dy),hole_m2=float(hole.sum()*dx*dy),mounds=count,max_mm=float(depth[valid].max()*1000),mean_ground_mm=float(depth[ground].mean()*1000) if ground.any() else 0,mean_path_mm=float(depth[paved].mean()*1000) if paved.any() else 0,path_covered_pct=float(100*np.mean(score[paved]>0)) if paved.any() else 0,bank_mm=float(bank.max()*1000))\n'
        '    return z,ang,valid,score,depth,dx,dy,paved,hole,stats\n'
        '\n'
        '\n'
        "def generate(source,dest,paths=None,units='auto',up='+Z',actual_size=None,mode='auto',detail=75,optimize=55,budget=100000,**kwargs):\n"
        '    source=Path(source); dest=Path(dest)\n'
        "    if dest.suffix.lower().lstrip('.') not in OUTPUT_FORMATS or dest.resolve()==source.resolve() or (paths and dest.resolve()==Path(paths).resolve()): raise ValueError('Виберіть окремий вихідний файл STL, 3DM, 3DS або OBJ.')\n"
        "    if not 0<=detail<=100 or not 0<=optimize<=95 or not 500<=budget<=2000000: raise ValueError('Перевірте деталізацію, оптимізацію та ліміт полігонів.')\n"
        '    tri,pt,span,origin,transform,factor,chosen,nparts,npaths=prepare(source,paths,units,up,actual_size,mode)\n'
        "    if mode=='auto' and not paths and not len(pt): raise ValueError('Не вдалося відокремити доріжки у STL. Виберіть окремий STL доріжок або режим «Лише природний сніг».')\n"
        '    # Fine field resolution is independent of final face budget. Distant ground\n'
        '    # receives coarse polygons, while paths and their snow banks retain fine cells.\n'
        '    nominal=.48*(.055/.48)**(detail/100)\n'
        '    desired=min(nominal,.14) if len(pt) else nominal\n'
        '    s=max(desired,math.sqrt(np.prod(span[:2])/2_200_000),max(span[:2])/5000)\n'
        '    while (math.ceil(span[0]/s)+1)*(math.ceil(span[1]/s)+1)>2_600_000: s*=1.05\n'
        '    f=fields(tri,pt,span,s,**kwargs)\n'
        '    z,ang,valid,score,depth,dx,dy,paved,hole,stats=f\n'
        "    if len(pt) and not paved.any(): raise ValueError('Доріжки не збігаються з поверхнею ділянки. Перевірте координати, масштаб і висоту STL.')\n"
        '    near=np.zeros_like(valid)\n'
        '    if paved.any():\n'
        "        near=distance_transform_edt(~paved,sampling=(dy,dx))<=max(.5,kwargs.get('bank_width',.65)*1.5)\n"
        "    if hole.any(): near|=distance_transform_edt(~hole,sampling=(dy,dx))<=max(.3,kwargs.get('house_radius',1.2))\n"
        '    ref=near[:-1,:-1]|near[1:,:-1]|near[:-1,1:]|near[1:,1:]\n'
        '    # Protect snow/no-snow contours even away from paving.\n'
        '    positive=score>0\n'
        '    ref|=(positive[:-1,:-1]!=positive[1:,1:])|(positive[1:,:-1]!=positive[:-1,1:])|(positive[:-1,:-1]!=positive[1:,:-1])\n'
        '    # Optimization changes distant spacing, not the resolution of path edges.\n'
        '    coarse=max(2,int(round((.45+optimize/100*1.55)/max(dx,dy))))\n'
        "    method='адаптивна сітка — деталізація біля доріжок'\n"
        '    fine=1\n'
        '    def build(fine,coarse): return mesh_snow(*f[:7],75,adaptive=(ref,fine,coarse))[0]\n'
        '    m=build(fine,coarse); before=len(m.faces)\n'
        '    while len(m.faces)>budget and coarse<max(ref.shape)*2:\n'
        '        coarse*=2; q=build(fine,coarse)\n'
        '        if len(q.faces)>=len(m.faces): break\n'
        '        m=q\n'
        '    if len(m.faces)>budget:\n'
        "        raise ValueError(f'Для збереження хвилястості потрібно більше полігонів (зараз {len(m.faces):,}). Збільште ліміт або експортуйте меншу ділянку. Деталізацію біля доріжок автоматично не знижуємо.')\n"
        "    if not m.is_watertight or m.volume<=0: raise ValueError('Сітка не замкнена.')\n"
        '    m.vertices+=origin\n'
        '    suffix=dest.suffix.lower()\n'
        "    if suffix=='.3ds': export_3ds(m,dest)\n"
        "    elif suffix=='.obj': export_obj(m,dest)\n"
        "    elif suffix=='.3dm': export_3dm(m,dest)\n"
        "    else: m.vertices=m.vertices@transform.T/factor; m.export(dest,file_type='stl')\n"
        '    return dict(**f[-1],before=before,triangles=len(m.faces),step_mm=max(f[5:7])*1000,method=method,watertight=m.is_watertight,units=chosen,span=span.tolist(),components=nparts,path_components=npaths,output=str(dest))\n'
        '\n'
        '\n'
    ),
}

# UI strings: Ukrainian, Russian, English. Engine keys remain language-independent.
LANGS = ('Українська','Русский','English')
L = {
 'home': ('Головне меню','Главное меню','Main menu'),
 'choose': ('Виберіть тип поверхні','Выберите тип поверхности','Choose a surface type'),
 'roof': ('Дах','Крыша','Roof'), 'terrace': ('Тераса','Терраса','Terrace'), 'garden': ('Двір','Двор','Yard'),
 'roof_desc': ('Скати, комини, ринви, бурульки та снігозатримувачі','Скаты, дымоходы, желоба, сосульки и снегозадержатели','Roof slopes, chimneys, gutters, icicles and snow guards'),
 'terrace_desc': ('Відкриті тераси, ганки та сходинки','Открытые террасы, крыльцо и ступени','Open terraces, porches and steps'),
 'garden_desc': ('Земля, доріжки, відмостка та кучугури','Земля, дорожки, отмостка и сугробы','Ground, paths, paving and snowdrifts'),
 'language': ('Мова','Язык','Language'), 'back': ('← Головне меню','← Главное меню','← Main menu'),
 'source_roof': ('Вхідна поверхня (STL)','Входная поверхность (STL)','Input roof (STL)'),
 'source_terrace': ('Тераса / ганок / сходи (STL)','Терраса / крыльцо / ступени (STL)','Terrace / porch / steps (STL)'),
 'source_garden': ('Ділянка + доріжки (STL)','Участок + дорожки (STL)','Site + paths (STL)'),
 'paths': ('Лише доріжки (необов’язково)','Только дорожки (необязательно)','Paths only (optional)'),
 'dest': ('Вихідний файл','Выходной файл','Output file'), 'format': ('Формат виходу','Формат экспорта','Output format'),
 'mode': ('Режим','Режим','Mode'), 'units': ('Одиниці STL','Единицы STL','STL units'), 'up': ('Вісь вгору','Ось вверх','Up axis'),
 'actual_size': ('Реальний найбільший габарит, м','Реальный наибольший габарит, м','Actual largest dimension, m'),
 'thickness': ('Основний шар снігу','Основной слой снега','Base snow depth'),
 'roof_thickness': ('Товщина снігу, мм','Толщина снега, мм','Snow depth, mm'),
 'coverage': ('Базове покриття','Базовое покрытие','Base coverage'), 'uneven': ('Нерівномірність','Неравномерность','Unevenness'),
 'slide': ('Вплив нахилу / зсув','Влияние уклона / сдвиг','Slope influence / sliding'), 'eave': ('Накопичення внизу скату','Накопление внизу ската','Eave accumulation'),
 'detail': ('Деталізація','Детализация','Detail'), 'optimize': ('Оптимізація (ціль)','Оптимизация (цель)','Optimization (target)'),
 'budget': ('Ліміт трикутників','Лимит треугольников','Triangle limit'), 'max_slope': ('Макс. нахил, °','Макс. уклон, °','Max. slope, °'), 'seed': ('Seed','Seed','Seed'),
 'caps': ('Сніг на верхівках коминів (авто)','Снег на верхушках дымоходов (авто)','Chimney snow caps (auto)'),
 'ice': ('Бурульки з ринв / карнизів','Сосульки с желобов / карнизов','Icicles from gutters / eaves'),
 'ice_density': ('Густота бурульок, шт/м','Плотность сосулек, шт/м','Icicle density, per m'), 'ice_length': ('Макс. довжина бурульки, мм','Макс. длина сосульки, мм','Max. icicle length, mm'),
 'fallback': ('Доповнювати бурульки з карнизів (авто)','Дополнять сосульки с карнизов (авто)','Supplement icicles from eaves (auto)'),
 'separate_ice': ('Окремий файл бурульок (для матеріалу льоду)','Отдельный файл сосулек (для материала льда)','Separate icicle file (for ice material)'),
 'guards': ('Накопичення біля снігозатримувачів (авто)','Накопление у снегозадержателей (авто)','Snow guard accumulation (auto)'),
 'clearing_garden': ('Очищення доріжок','Очистка дорожек','Path clearing'), 'edge_width': ('Сніг заходить на доріжку','Снег заходит на дорожку','Snow encroachment onto paths'),
 'path_waves': ('Хвилястість краю доріжок','Волнистость края дорожек','Path edge waviness'), 'path_patches': ('Залишки снігу всередині доріжок','Остатки снега внутри дорожек','Snow patches on paths'),
 'path_patch_size': ('Розмір снігових плям','Размер снежных пятен','Snow patch size'), 'bank_height_garden': ('Додаткова висота валиків','Дополнительная высота валиков','Extra snow bank height'), 'bank_width_garden': ('Ширина валиків','Ширина валиков','Snow bank width'),
 'house_snow': ('Сніг біля будинку','Снег у дома','Snow near house'), 'house_radius': ('Зона зменшення біля будинку','Зона уменьшения у дома','House falloff distance'),
 'mounds': ('Кількість кучугур','Количество сугробов','Number of snowdrifts'), 'mound_height': ('Висота кучугур (додаткова)','Высота сугробов (дополнительная)','Extra drift height'), 'mound_radius': ('Радіус кучугур','Радиус сугробов','Drift radius'),
 'facade': ('Сторона фасаду (локальні осі)','Сторона фасада (локальные оси)','Facade side (local axes)'), 'clearing_terrace': ('Очищення поверхні','Очистка поверхности','Surface clearing'), 'waves': ('Хвилястість проталин','Волнистость проталин','Patch edge waviness'), 'patch_size': ('Розмір проталин','Размер проталин','Bare patch size'), 'uneven_terrace': ('Нерівномірність товщини','Неравномерность толщины','Depth variation'),
 'bank_height_terrace': ('Додаткова висота по краях','Дополнительная высота по краям','Extra edge height'), 'bank_width_terrace': ('Ширина крайового накопичення','Ширина краевого накопления','Edge accumulation width'), 'wall_reduction': ('Зменшення снігу біля фасаду','Уменьшение снега у фасада','Facade snow reduction'), 'wall_radius': ('Зона впливу фасаду','Зона влияния фасада','Facade influence distance'), 'corner_height': ('Додаткова висота в кутах','Дополнительная высота в углах','Extra corner height'), 'step_thickness': ('Основний сніг на сходинках','Основной снег на ступенях','Base snow on steps'), 'pass_width': ('Ширина проходу (режим ганку)','Ширина прохода (режим крыльца)','Walkway width (porch mode)'), 'pass_pos': ('Положення проходу','Положение прохода','Walkway position'),
 'roof_auto': ('Авто — за нахилом','Авто — по уклону','Auto — slope aware'), 'roof_flat': ('Рівномірний — без зсуву','Равномерный — без сдвига','Uniform — no sliding'),
 'garden_auto': ('Авто — земля + доріжки','Авто — земля + дорожки','Auto — ground + paths'), 'garden_natural': ('Лише природний сніг','Только естественный снег','Natural snow only'), 'garden_paths': ('Уся модель — доріжки','Вся модель — дорожки','Entire model is paving'),
 'terrace_natural': ('Неочищена тераса','Неочищенная терраса','Uncleared terrace'), 'terrace_partial': ('Частково очищена тераса','Частично очищенная терраса','Partially cleared terrace'), 'terrace_porch': ('Ганок / сходи — очищений прохід','Крыльцо / ступени — очищенный проход','Porch / steps — cleared walkway'),
 'side_auto': ('Авто (приблизно)','Авто (приблизительно)','Auto (approximate)'), 'side_none': ('Без фасаду','Без фасада','No facade'), 'side_xmin': ('X мінімум','X минимум','X minimum'), 'side_xmax': ('X максимум','X максимум','X maximum'), 'side_ymin': ('Y мінімум','Y минимум','Y minimum'), 'side_ymax': ('Y максимум','Y максимум','Y maximum'),
 'auto': ('Авто','Авто','Auto'), 'mm': ('мм','мм','mm'), 'm': ('м','м','m'), 'count': ('шт','шт','pcs'), 'per_m': ('шт/м','шт/м','/m'),
 'diagnose': ('Діагностика STL','Диагностика STL','STL diagnostics'), 'generate': ('Згенерувати 3D-сніг','Сгенерировать 3D-снег','Generate 3D snow'),
 'ready': ('Виберіть STL та налаштування.','Выберите STL и настройки.','Choose an STL and settings.'), 'working': ('Обробка геометрії…','Обработка геометрии…','Processing geometry…'), 'done': ('Готово','Готово','Done'), 'error': ('Помилка','Ошибка','Error'), 'result': ('Результат','Результат','Result'),
 'overwrite': ('Замінити наявний файл?','Заменить существующий файл?','Replace existing file?'), 'files': ('Виберіть вхідний та вихідний файли.','Выберите входной и выходной файлы.','Choose input and output files.'), 'invalid': ('Перевірте числові параметри та формат файлів.','Проверьте числовые параметры и формат файлов.','Check numeric settings and file formats.'), 'busy_close': ('Генерація ще триває. Закрити програму?','Генерация ещё идёт. Закрыть программу?','Processing is still running. Close the program?'),
 'roof_note': ('На схилах сніг тане від коника вниз. Авто-масштаб STL є припущенням; перевірте габарити. 3DS / OBJ / 3DM — метри, Z вгору; STL — вихідні одиниці. 3DS: імпорт 1000 мм/од.','На скатах снег тает от конька вниз. Автомасштаб STL — предположение; проверьте габариты. 3DS / OBJ / 3DM — метры, Z вверх; STL — исходные единицы. 3DS: импорт 1000 мм/ед.','Snow melts downhill from the ridge. STL auto-scale is an estimate; check dimensions. 3DS / OBJ / 3DM use metres, Z-up; STL uses source units. 3DS import: 1000 mm/unit.'),
 'garden_note': ('Адаптивна сітка: дрібна біля доріжок. Якщо ліміт замалий, збільшіть його. Якщо авто не знаходить доріжки, додайте їх окремим STL з тими ж координатами. Пустота будинку має бути реальною. 3DS / OBJ / 3DM — метри, Z вгору; STL — вихідні одиниці.','Адаптивная сетка: мелкая у дорожек. Если лимит мал, увеличьте его. Если авто не находит дорожки, добавьте отдельный STL с теми же координатами. Пустота дома должна быть реальной. 3DS / OBJ / 3DM — метры, Z вверх; STL — исходные единицы.','Adaptive mesh: fine near paths. Increase the triangle limit if needed. If auto detection fails, add a separate paths STL with matching coordinates. The house footprint must be a real hole. 3DS / OBJ / 3DM use metres, Z-up; STL uses source units.'),
 'terrace_note': ('Експортуйте лише відкриті поверхні та сходи, без будинку, даху й меблів. Авто-фасад — припущення. У неочищеному режимі очищення ігнорується. 3DS / OBJ / 3DM — метри, Z вгору; STL — вихідні одиниці.','Экспортируйте только открытые поверхности и ступени, без дома, крыши и мебели. Авто-фасад — предположение. В неочищенном режиме очистка игнорируется. 3DS / OBJ / 3DM — метры, Z вверх; STL — исходные единицы.','Export only open surfaces and steps, without the house, roof or furniture. Auto facade detection is approximate. Clearing is ignored in uncleared mode. 3DS / OBJ / 3DM use metres, Z-up; STL uses source units.'),
 'triangles': ('Трикутники','Треугольники','Triangles'), 'dimensions': ('Габарити X / Y / Z','Габариты X / Y / Z','Dimensions X / Y / Z'), 'scale': ('Масштаб','Масштаб','Scale'), 'step': ('Крок сітки','Шаг сетки','Grid spacing'), 'closed': ('Замкнена сітка','Замкнутая сетка','Watertight mesh'), 'yes': ('так','да','yes'), 'no': ('ні','нет','no'), 'node_coverage': ('Покриття вузлів','Покрытие узлов','Node coverage'), 'components': ('Компоненти','Компоненты','Components'), 'chimneys': ('Верхівки коминів','Верхушки дымоходов','Chimney caps'), 'gutters': ('Ринви','Желоба','Gutters'), 'retainers': ('Снігозатримувачі','Снегозадержатели','Snow guards'), 'icicles': ('Бурульки','Сосульки','Icicles'), 'eave_points': ('Карнизні точки','Карнизные точки','Eave points'), 'approximate': ('Карнизи розпізнано приблизно.','Карнизы распознаны приблизительно.','Eaves estimated approximately.'), 'no_ice': ('УВАГА: бурульок не створено.','ВНИМАНИЕ: сосульки не созданы.','WARNING: no icicles generated.'), 'no_guards': ('УВАГА: снігозатримувачі не розпізнано.','ВНИМАНИЕ: снегозадержатели не распознаны.','WARNING: no snow guards detected.'), 'ground': ('Земля','Земля','Ground'), 'paving': ('Доріжки','Дорожки','Paths'), 'holes': ('Внутрішні пустоти','Внутренние пустоты','Internal holes'), 'path_components': ('Кандидати доріжок','Кандидаты дорожек','Path candidates'), 'no_paths': ('УВАГА: доріжки не знайдено.','ВНИМАНИЕ: дорожки не найдены.','WARNING: no paths detected.'), 'path_cover': ('Сніг на доріжках (вузли)','Снег на дорожках (узлы)','Path snow coverage (nodes)'), 'max_depth': ('Макс. товщина','Макс. толщина','Max. depth'), 'regions': ('Горизонтальні зони','Горизонтальные зоны','Horizontal regions'), 'steps': ('Ймовірні сходинки','Вероятные ступени','Likely steps'), 'heights': ('Локальні висоти зон','Локальные высоты зон','Local region heights'), 'method': ('Метод','Метод','Method'), 'valid_faces': ('Придатні грані','Подходящие грани','Eligible faces'), 'min_slope': ('Мін. нахил','Мин. уклон','Min. slope'), 'projection': ('Сума проєкцій','Сумма проекций','Projected area sum'),
 'dependency': ('Відсутня бібліотека. Встановіть: py -m pip install numpy scipy trimesh','Отсутствует библиотека. Установите: py -m pip install numpy scipy trimesh','Missing dependency. Install: py -m pip install numpy scipy trimesh'),
}
# Numeric controls use original defaults and ranges; format selections use stable keys.
# key, label, default, minimum, maximum, unit, decimals
GARDEN = [
 ('thickness','thickness',120,5,500,'mm',0),('uneven','uneven',35,0,100,'%',0),('clearing','clearing_garden',100,0,100,'%',0),('edge_width','edge_width',.28,.03,1.2,'m',2),('path_waves','path_waves',80,0,100,'%',0),('path_patches','path_patches',12,0,100,'%',0),('path_patch_size','path_patch_size',.9,.2,3,'m',2),('bank_height','bank_height_garden',220,0,800,'mm',0),('bank_width','bank_width_garden',.65,.15,2,'m',2),('house_snow','house_snow',10,0,100,'%',0),('house_radius','house_radius',1.2,.1,5,'m',2),('mounds','mounds',6,0,50,'count',0),('mound_height','mound_height',180,0,800,'mm',0),('mound_radius','mound_radius',1.1,.2,4,'m',2),('detail','detail',75,0,100,'%',0),('optimize','optimize',55,0,95,'%',0)]
TERRACE = [
 ('thickness','thickness',50,5,300,'mm',0),('clearing','clearing_terrace',65,0,99,'%',0),('waves','waves',80,0,100,'%',0),('patch_size','patch_size',.8,.15,3,'m',2),('uneven','uneven_terrace',35,0,100,'%',0),('bank_height','bank_height_terrace',80,0,300,'mm',0),('bank_width','bank_width_terrace',.35,.08,1.5,'m',2),('wall_reduction','wall_reduction',80,0,100,'%',0),('wall_radius','wall_radius',.4,.05,2,'m',2),('corner_height','corner_height',50,0,250,'mm',0),('step_thickness','step_thickness',30,1,150,'mm',0),('pass_width','pass_width',.9,.3,3,'m',2),('pass_pos','pass_pos',50,0,100,'%',0),('detail','detail',75,0,100,'%',0),('optimize','optimize',55,0,95,'%',0)]
ROOF = [('coverage','coverage',100,1,100,'%',0),('unevenness','uneven',35,0,100,'%',0),('slide','slide',100,0,100,'%',0),('eave','eave',70,0,100,'%',0),('detail','detail',45,0,100,'%',0),('optimize','optimize',70,0,95,'%',0)]
SPECS={'roof':ROOF,'terrace':TERRACE,'garden':GARDEN}
VERSIONS={'roof':'4.3','terrace':'1.0','garden':'1.2'}
MODES={'roof':('auto','flat'),'garden':('auto','natural','paths'),'terrace':('natural','partial','porch')}
SIDES=('auto','none','xmin','xmax','ymin','ymax')
UNITS=('auto','km (STL ×1000)','m','cm','mm','ft','in')
AXES=('+Z','-Z','+Y','-Y','+X','-X')
FORMATS=('stl','3dm','3ds','obj')
FILTERS=[('3D Studio','*.3ds'),('Wavefront OBJ','*.obj'),('STL','*.stl'),('Rhino 3DM','*.3dm')]
SUFFIX={'roof':'_snow','terrace':'_terrace_snow','garden':'_site_snow'}
ENGINES={}
def engine(kind):
    if kind not in ENGINES:
        module=types.ModuleType('_snow_'+kind)
        exec(compile(ENGINE_SOURCES[kind], '<embedded '+kind+'>', 'exec'),module.__dict__)
        ENGINES[kind]=module
    return ENGINES[kind]

def defaults(kind):
    d=dict(source='',dest='',format='stl' if kind=='roof' else '3ds',mode='partial' if kind=='terrace' else 'auto',units='auto',up='+Z',actual_size='',budget='100000' if kind=='garden' else '30000',seed='42')
    d.update({key:default for key,_,default,*_ in SPECS[kind]})
    if kind=='roof': d.update(thickness='70',max_slope='75',caps=True,ice=True,ice_density=2.,ice_length='400',fallback=True,separate_ice=False,guards=True)
    elif kind=='terrace': d.update(facade='auto')
    else: d.update(paths='')
    return d

def tr(key,lang): return L.get(key,(key,key,key))[lang]
def number(v): return float(str(v).strip().replace(',','.'))
def arguments(kind,d):
    a={key:float(d[key]) for key,*_ in SPECS[kind]}
    a.update(units=d['units'],up=d['up'],actual_size=number(d['actual_size']) if str(d['actual_size']).strip() else None,mode=d['mode'],budget=int(d['budget']),seed=int(d['seed']))
    if a['seed']<0 or not all(math.isfinite(v) for v in a.values() if isinstance(v,(int,float))): raise ValueError('invalid')
    if kind=='roof':
        a.update(thickness=number(d['thickness']),max_slope=number(d['max_slope']),ice_length=number(d['ice_length']),ice_density=float(d['ice_density']),**{k:bool(d[k]) for k in ('caps','ice','fallback','separate_ice','guards')})
    elif kind=='garden': a.update(paths=d['paths'].strip() or None,mounds=round(a['mounds']))
    else: a.update(facade=d['facade'])
    return a

def diagnose(kind,source,a):
    e=engine(kind); np=e.np
    if kind=='roof':
        tri=e.load_triangles(source); factor,chosen=e.scale_factor(tri,a['units'],a['actual_size']); span=np.ptp(tri.reshape(-1,3),axis=0)*factor
        n=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]); norm=np.linalg.norm(n,axis=1); active=norm>0; axes=[]
        for i,axis in enumerate('XYZ'):
            ratio=np.divide(np.abs(n[:,i]),norm,out=np.zeros_like(norm),where=active); slope=np.degrees(np.arccos(np.clip(ratio,0,1))); ok=active&(slope<=a['max_slope']+1e-6)
            axes.append((axis,int(ok.sum()),float(slope[active].min()) if active.any() else 90.,float(np.abs(n[ok,i]).sum()*.5*factor**2)))
        return dict(span=span,units=chosen,triangles=len(tri),axes=axes)
    if kind=='garden':
        tri,pt,span,_,_,_,chosen,nparts,npaths=e.prepare(source,**{k:a[k] for k in ('paths','units','up','actual_size','mode')}); f=e.fields(tri,pt,span,max(.18,math.sqrt(np.prod(span[:2])/120000)),mounds=0)
        return dict(span=span,units=chosen,components=nparts,path_components=npaths,**f[-1])
    tri,span,_,_,_,chosen=e.prepare(source,**{k:a[k] for k in ('units','up','actual_size')}); s=max(.05,math.sqrt(np.prod(span[:2])/350000)); z,ang,_,dx,dy=e.raster(tri,s); valid=np.isfinite(z)&(ang<=12); labs,info,main,steps=e.regions(z,valid,dx,dy)
    return dict(span=span,units=chosen,regions=len(info),steps=len(steps),facade=e.choose_side(a['facade'],span,main,steps),heights=[r['h'] for r in sorted(info,key=lambda r:r['h'])[:30]])
# Translate known engine errors without changing the original geometry code.
ERRORS = {
'STL не містить трикутників.': ('STL не содержит треугольников.','STL contains no triangles.'),
'STL містить некоректні координати.': ('STL содержит некорректные координаты.','STL contains invalid coordinates.'),
'Некоректні габарити STL.': ('Некорректные габариты STL.','Invalid STL dimensions.'),
'Реальний найбільший габарит має бути додатним (у метрах).': ('Реальный наибольший габарит должен быть положительным (в метрах).','Actual largest dimension must be positive (in metres).'),
'Сітка надто велика. Зменште деталізацію.': ('Сетка слишком большая. Уменьшите детализацию.','Mesh grid is too large. Reduce detail.'),
'Поверхня надто вузька або крок завеликий. Збільште деталізацію.': ('Поверхность слишком узкая или шаг слишком большой. Увеличьте детализацию.','Surface too narrow or grid too coarse. Increase detail.'),
'Сніг не утримується за цих параметрів. Збільште покриття або зменште вплив нахилу.': ('Снег не удерживается при этих параметрах. Увеличьте покрытие или уменьшите влияние уклона.','No snow remains with these settings. Increase coverage or reduce slope influence.'),
'Не вдалося замкнути геометрію. Змініть деталізацію або Seed.': ('Не удалось замкнуть геометрию. Измените детализацию или Seed.','Could not create a closed mesh. Change detail or seed.'),
'Для 3DM встановіть бібліотеку: py -m pip install rhino3dm': ('Для 3DM установите библиотеку: py -m pip install rhino3dm','For 3DM install: py -m pip install rhino3dm'),
'Некоректна сітка 3DM.': ('Некорректная сетка 3DM.','Invalid 3DM mesh.'),
'Помилка запису 3DM.': ('Ошибка записи 3DM.','3DM write failed.'),
'Помилка перевірки 3DM.': ('Ошибка проверки 3DM.','3DM validation failed.'),
'Координати поза діапазоном 3DS.': ('Координаты вне диапазона 3DS.','Coordinates exceed 3DS range.'),
'Некоректний масштаб. Вкажіть фактичний максимальний габарит ділянки (м).': ('Некорректный масштаб. Укажите фактический максимальный габарит участка (м).','Invalid scale. Enter the actual largest site dimension (m).'),
'STL доріжок виходить за межі ділянки. Експортуйте обидва файли з однаковими координатами та масштабом.': ('STL дорожек выходит за границы участка. Экспортируйте оба файла с одинаковыми координатами и масштабом.','Paths STL exceeds site bounds. Export both files with matching coordinates and scale.'),
'Перевірте нерівність краю, залишки снігу та розмір плям.': ('Проверьте неровность края, остатки снега и размер пятен.','Check edge waviness, snow patches and patch size.'),
'Немає верхніх поверхонь.': ('Нет верхних поверхностей.','No upper surfaces found.'),
'Виберіть окремий вихідний файл STL, 3DM, 3DS або OBJ.': ('Выберите отдельный выходной файл STL, 3DM, 3DS или OBJ.','Choose a separate STL, 3DM, 3DS or OBJ output file.'),
'Перевірте деталізацію, оптимізацію та ліміт полігонів.': ('Проверьте детализацию, оптимизацию и лимит полигонов.','Check detail, optimization and triangle limit.'),
'Не вдалося відокремити доріжки у STL. Виберіть окремий STL доріжок або режим «Лише природний сніг».': ('Не удалось отделить дорожки в STL. Выберите отдельный STL дорожек или режим «Только естественный снег».','Could not identify paths in the STL. Choose a separate paths STL or Natural snow only mode.'),
'Доріжки не збігаються з поверхнею ділянки. Перевірте координати, масштаб і висоту STL.': ('Дорожки не совпадают с поверхностью участка. Проверьте координаты, масштаб и высоту STL.','Paths do not align with the site surface. Check coordinates, scale and STL height.'),
'Сітка не замкнена.': ('Сетка не замкнута.','Mesh is not watertight.'),
'Немає придатних поверхонь. Перевірте вісь вгору та нахил.': ('Нет подходящих поверхностей. Проверьте ось вверх и уклон.','No eligible surfaces. Check up axis and slope.'),
'Вхід: STL; вихід: STL, 3DM, 3DS або OBJ.': ('Вход: STL; выход: STL, 3DM, 3DS или OBJ.','Input: STL; output: STL, 3DM, 3DS or OBJ.'),
'Некоректні параметри.': ('Некорректные параметры.','Invalid settings.'),
'Дуже малий масштаб. Вкажіть реальний максимальний габарит у метрах.': ('Слишком малый масштаб. Укажите реальный максимальный габарит в метрах.','Scale is too small. Enter the actual largest dimension in metres.'),
'Немає горизонтальної проєкції. Перевірте вісь.': ('Нет горизонтальной проекции. Проверьте ось.','No horizontal projection. Check axis.'),
'Перевірте параметри бурульок.': ('Проверьте параметры сосулек.','Check icicle settings.'),
'Ліміт полігонів надто малий для цієї форми. Збільште ліміт або зменште покриття.': ('Лимит полигонов слишком мал для этой формы. Увеличьте лимит или уменьшите покрытие.','Triangle limit is too low for this shape. Increase the limit or reduce coverage.'),
'Не вдалося виконати ліміт полігонів.': ('Не удалось соблюсти лимит полигонов.','Could not meet the triangle limit.'),
'Файл бурульок збігається з вхідним STL.': ('Файл сосулек совпадает с входным STL.','Icicle output matches the input STL.'),
'Перевірте одиниці та вісь.': ('Проверьте единицы и ось.','Check units and axis.'),
'Неправдоподібний габарит тераси. Вкажіть реальний найбільший габарит у метрах.': ('Неправдоподобный габарит террасы. Укажите реальный наибольший габарит в метрах.','Implausible terrace size. Enter the actual largest dimension in metres.'),
'Не знайдено горизонтальних майданчиків. Перевірте вісь та деталізацію.': ('Не найдены горизонтальные площадки. Проверьте ось и детализацию.','No horizontal platforms found. Check axis and detail.'),
'Не знайдено поверхні з нахилом до 12°. Перевірте вісь вгору.': ('Не найдены поверхности с уклоном до 12°. Проверьте ось вверх.','No surface with slope up to 12°. Check up axis.'),
'Вхід STL, вихід окремий STL, OBJ, 3DS або 3DM.': ('Вход STL, выход отдельный STL, OBJ, 3DS или 3DM.','Input STL; output a separate STL, OBJ, 3DS or 3DM.'),
'Перевірте режим, деталізацію та ліміт.': ('Проверьте режим, детализацию и лимит.','Check mode, detail and triangle limit.'),
'Усе очищено. Зменште відсоток очищення.': ('Всё очищено. Уменьшите процент очистки.','Everything is cleared. Reduce the clearing percentage.'),
'Некоректна замкнена сітка.': ('Некорректная замкнутая сетка.','Invalid closed mesh.'),
}
METHODS={'без спрощення':('без упрощения','no simplification'),'QEM (спрощення сітки)':('QEM (упрощение сетки)','QEM (mesh simplification)'),'укрупнення сітки':('укрупнение сетки','grid coarsening'),'адаптивна сітка — деталізація біля доріжок':('адаптивная сетка — детализация у дорожек','adaptive mesh — detail near paths')}
def local_error(exc,lang):
    s=str(exc)
    if isinstance(exc,ImportError): return tr('dependency',lang)+'\n\n'+s
    if s in ('invalid','files'): return tr(s,lang)
    if lang==0: return s
    if s in ERRORS: return ERRORS[s][lang-1]
    if s.startswith('Для збереження хвилястості'):
        n=re.search(r'\(зараз ([\d,]+)\)',s); n=n.group(1) if n else '?'
        return (f'Для сохранения волнистости нужно больше полигонов ({n}). Увеличьте лимит или уменьшите участок. Детализация у дорожек сохраняется.',f'More triangles are needed to preserve waviness ({n}). Increase the limit or use a smaller site. Path detail is preserved.')[lang-1]
    if s.startswith('Ліміт ') and 'сходинок' in s:
        n=s.split()[1]; return (f'Лимит {n} слишком мал для сохранения ступеней и проталин. Увеличьте лимит или уменьшите детализацию.',f'Limit {n} is too low to preserve steps and bare patches. Increase it or reduce detail.')[lang-1]
    if s.startswith('Габарит ') and 'масштаб STL' in s:
        n=s.split()[1]; return (f'Габарит {n} м — проверьте масштаб STL. Для M14Dax: auto или 28.016 м.',f'Dimension {n} m — check STL scale. For M14Dax: auto or 28.016 m.')[lang-1]
    return s # Native OS / library errors retain their original details.

def report(kind,r,lang,settings,diag=False):
    t=lambda k:tr(k,lang); lines=[]
    def add(k,v): lines.append(f'{t(k)}: {v}')
    if 'span' in r: add('dimensions',' / '.join(f'{v:.3f}' for v in r['span'])+' '+t('m'))
    if 'units' in r:
        scale=str(r['units']); scale=scale.replace('м (за реальним габаритом)',('м (за реальним габаритом)','м (по реальному габариту)','m (from actual dimension)')[lang]); add('scale',scale)
    if 'triangles' in r: add('triangles',f'{r["before"]:,} → {r["triangles"]:,}' if 'before' in r else f'{r["triangles"]:,}')
    if 'method' in r: add('method',r['method'] if lang==0 else METHODS.get(r['method'],(r['method'],r['method']))[lang-1])
    if 'step' in r or 'step_mm' in r: add('step',f'{r.get("step",r.get("step_mm")):.1f} {t("mm")}')
    if 'coverage' in r: add('node_coverage',f'{r["coverage"]:.1f}%')
    if 'watertight' in r: add('closed',t('yes' if r['watertight'] else 'no'))
    if 'axes' in r:
        for axis,n,slope,area in r['axes']: lines.append(f'{axis}: {t("valid_faces")} {n:,}; {t("min_slope")} {slope:.1f}°; {t("projection")} {area:.3g} m²')
    for key,label in [('components','components'),('caps','chimneys'),('gutters','gutters'),('retainers','retainers'),('icicles','icicles'),('eave_points','eave_points'),('path_components','path_components'),('mounds','mounds'),('regions','regions'),('steps','steps')]:
        if key in r: add(label,r[key])
    for key,label in [('ground_m2','ground'),('paths_m2','paving'),('hole_m2','holes')]:
        if key in r: add(label,f'{r[key]:.1f} m²')
    if 'path_covered_pct' in r and not diag: add('path_cover',f'{r["path_covered_pct"]:.1f}%')
    if 'max_mm' in r and not diag: add('max_depth',f'{r["max_mm"]:.1f} {t("mm")}')
    if 'facade' in r: add('facade',t('side_'+r['facade']))
    if 'heights' in r: add('heights',', '.join(f'{v:.3f}' for v in r['heights'])+' '+t('m'))
    if r.get('approximate'): lines.append(t('approximate'))
    if kind=='roof' and not diag:
        if settings['ice'] and not r.get('icicles'): lines.append(t('no_ice'))
        if settings['guards'] and not r.get('retainers'): lines.append(t('no_guards'))
    if kind=='garden' and settings['mode']=='auto' and r.get('paths_m2',0)==0: lines.append(t('no_paths'))
    for key in ('path','output','ice_path'):
        if r.get(key): lines.append(str(r[key]))
    return '\n'.join(lines)

class App:
    def __init__(self,root):
        self.root=root; self.kind=None; self.busy=False; self.vars={}; self.state={k:defaults(k) for k in SPECS}; self.q=queue.Queue()
        self.config_path=Path(os.environ.get('APPDATA') or Path.home()/'.config')/'AC25SnowGenerator'/'settings.json'
        self.lang=0
        try:
            n=int(json.loads(self.config_path.read_text(encoding='utf-8')).get('language',0)); self.lang=n if 0<=n<=2 else 0
        except (OSError,ValueError,TypeError,AttributeError): pass
        self.root.protocol('WM_DELETE_WINDOW',self.close)
        self.root.minsize(550,400); self.root.geometry(f'{min(900,root.winfo_screenwidth()-30)}x{min(850,root.winfo_screenheight()-90)}')
        style=ttk.Style(root)
        if 'vista' in style.theme_names(): style.theme_use('vista')
        elif 'clam' in style.theme_names(): style.theme_use('clam')
        style.configure('Title.TLabel',font=('Segoe UI',20,'bold')); style.configure('Subtitle.TLabel',font=('Segoe UI',11)); style.configure('Choice.TButton',font=('Segoe UI',15,'bold'),padding=(12,14)); style.configure('Action.TButton',font=('Segoe UI',11,'bold'),padding=8)
        self.render()
    def t(self,key): return tr(key,self.lang)
    def snapshot(self):
        if self.kind:
            for key,(v,choices) in self.vars.items():
                self.state[self.kind][key]=choices[v.current()] if choices is not None and v.current()>=0 else (v.get() if choices is None else self.state[self.kind][key])
    def navigate(self,kind):
        if self.busy: return
        self.snapshot(); self.kind=kind; self.render()
    def change_language(self,event=None):
        if self.busy: return
        self.snapshot(); self.lang=self.lang_combo.current()
        try:
            self.config_path.parent.mkdir(parents=True,exist_ok=True); self.config_path.write_text(json.dumps({'language':self.lang}),encoding='utf-8')
        except OSError: pass
        self.render()
    def close(self):
        if not self.busy or messagebox.askyesno(self.t('working'),self.t('busy_close'),parent=self.root): self.root.destroy()
    def render(self):
        self.root.unbind_all('<MouseWheel>'); self.root.unbind_all('<Button-4>'); self.root.unbind_all('<Button-5>')
        for child in self.root.winfo_children(): child.destroy()
        self.vars={}; self.root.title('AC25 Snow Generator 1.0'+(' — '+self.t(self.kind) if self.kind else ''))
        top=ttk.Frame(self.root,padding=(18,12)); top.pack(fill='x')
        if self.kind: self.back=ttk.Button(top,text=self.t('back'),command=lambda:self.navigate(None)); self.back.pack(side='left')
        else: ttk.Label(top,text='ARCHICAD 25  /  SNOW TOOLS',style='Subtitle.TLabel').pack(side='left')
        self.lang_combo=ttk.Combobox(top,values=LANGS,state='readonly',width=15); self.lang_combo.current(self.lang); self.lang_combo.pack(side='right'); self.lang_combo.bind('<<ComboboxSelected>>',self.change_language)
        ttk.Label(top,text=self.t('language')+':').pack(side='right',padx=8)
        ttk.Separator(self.root).pack(fill='x')
        if self.kind is None:
            f=ttk.Frame(self.root,padding=(35,28)); f.pack(fill='both',expand=True)
            ttk.Label(f,text='AC25 Snow Generator',style='Title.TLabel').pack(anchor='w',pady=(0,6))
            ttk.Label(f,text=self.t('choose'),style='Subtitle.TLabel').pack(anchor='w',pady=(0,18))
            for k in ('roof','terrace','garden'):
                ttk.Button(f,text=self.t(k)+'   /   v'+VERSIONS[k],style='Choice.TButton',command=lambda k=k:self.navigate(k)).pack(fill='x',pady=(8,2))
                ttk.Label(f,text=self.t(k+'_desc'),wraplength=650).pack(anchor='w',padx=8,pady=(0,8))
            ttk.Label(f,text='STL  /  3DS  /  OBJ  /  3DM',foreground='#687782').pack(side='bottom',anchor='w')
            return
        # Fixed bottom actions and scrollable settings.
        footer=ttk.Frame(self.root,padding=(16,8)); footer.pack(side='bottom',fill='x')
        self.status=tk.StringVar(value=self.t('ready')); ttk.Label(footer,textvariable=self.status,wraplength=800).pack(anchor='w')
        self.progress=ttk.Progressbar(footer,mode='indeterminate'); self.progress.pack(fill='x',pady=5)
        buttons=ttk.Frame(footer); buttons.pack(fill='x'); self.diag=ttk.Button(buttons,text=self.t('diagnose'),command=lambda:self.start(True)); self.diag.pack(side='left',fill='x',expand=True,padx=(0,6)); self.go=ttk.Button(buttons,text=self.t('generate'),style='Action.TButton',command=lambda:self.start(False)); self.go.pack(side='left',fill='x',expand=True)
        body=ttk.Frame(self.root); body.pack(fill='both',expand=True); canvas=tk.Canvas(body,highlightthickness=0,background=ttk.Style().lookup('TFrame','background')); bar=ttk.Scrollbar(body,orient='vertical',command=canvas.yview); bar.pack(side='right',fill='y'); canvas.pack(side='left',fill='both',expand=True); canvas.configure(yscrollcommand=bar.set)
        self.f=ttk.Frame(canvas,padding=(16,10)); win=canvas.create_window((0,0),window=self.f,anchor='nw'); self.f.columnconfigure(1,weight=1)
        self.f.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all'))); canvas.bind('<Configure>',lambda e:canvas.itemconfigure(win,width=e.width)); self.root.bind_all('<MouseWheel>',lambda e:canvas.yview_scroll(-int(e.delta/120),'units')); self.root.bind_all('<Button-4>',lambda e:canvas.yview_scroll(-1,'units')); self.root.bind_all('<Button-5>',lambda e:canvas.yview_scroll(1,'units'))
        self.row=0; k=self.kind
        ttk.Label(self.f,text=self.t(k)+'  /  v'+VERSIONS[k],style='Title.TLabel').grid(row=self.row,column=0,columnspan=3,sticky='w',pady=(0,10)); self.row+=1
        self.file_entry('source','source_'+k)
        if k=='garden': self.file_entry('paths','paths')
        self.file_entry('dest','dest'); self.combo('format','format',FORMATS,FORMATS,lambda e:self.output_name()); self.combo('mode','mode',MODES[k],[self.t(k+'_'+v) for v in MODES[k]])
        if k=='terrace': self.combo('facade','facade',SIDES,[self.t('side_'+v) for v in SIDES])
        self.combo('units','units',UNITS,[self.t('auto'),*UNITS[1:]]); self.combo('up','up',AXES,AXES); self.entry('actual_size','actual_size')
        if k=='roof': self.entry('thickness','roof_thickness')
        for spec in SPECS[k]: self.slider(*spec)
        self.entry('budget','budget'); self.entry('seed','seed')
        if k=='roof':
            self.entry('max_slope','max_slope'); self.check('caps'); self.check('ice'); self.slider('ice_density','ice_density',2.,0,6,'per_m',1); self.entry('ice_length','ice_length'); self.check('fallback'); self.check('separate_ice'); self.check('guards')
        ttk.Label(self.f,text=self.t(k+'_note'),wraplength=730,foreground='#53646f').grid(row=self.row,column=0,columnspan=3,sticky='w',pady=10)
    def variable(self,key,cls=tk.StringVar):
        v=cls(self.root,value=self.state[self.kind][key]); self.vars[key]=(v,None); return v
    def label(self,key): ttk.Label(self.f,text=self.t(key),wraplength=325).grid(row=self.row,column=0,sticky='w',pady=4)
    def file_entry(self,key,label):
        self.label(label); v=self.variable(key); ttk.Entry(self.f,textvariable=v).grid(row=self.row,column=1,sticky='ew',padx=8); ttk.Button(self.f,text='…',width=4,command=lambda:self.pick(key)).grid(row=self.row,column=2,sticky='e'); self.row+=1
    def entry(self,key,label):
        self.label(label); ttk.Entry(self.f,textvariable=self.variable(key),width=16).grid(row=self.row,column=1,sticky='w',padx=8); self.row+=1
    def combo(self,key,label,choices,display,callback=None):
        self.label(label); c=ttk.Combobox(self.f,values=display,state='readonly',width=34); c.current(choices.index(self.state[self.kind][key])); c.grid(row=self.row,column=1,sticky='ew',padx=8); self.vars[key]=(c,choices); self.row+=1
        if callback: c.bind('<<ComboboxSelected>>',callback)
    def slider(self,key,label,default,lo,hi,unit,dec):
        self.label(label); v=self.variable(key,tk.DoubleVar); read=tk.StringVar(self.root)
        def refresh(*_):
            x=v.get(); text=f'{x:.{dec}f} {self.t(unit)}'
            if key=='detail' and self.kind=='roof': text+=f' / {.4*(.05/.4)**(x/100)*1000:.0f} {self.t("mm")}'
            read.set(text)
        v.trace_add('write',refresh); refresh(); ttk.Scale(self.f,from_=lo,to=hi,variable=v).grid(row=self.row,column=1,sticky='ew',padx=8); ttk.Label(self.f,textvariable=read,width=16).grid(row=self.row,column=2,sticky='w'); self.row+=1
    def check(self,key): ttk.Checkbutton(self.f,text=self.t(key),variable=self.variable(key,tk.BooleanVar)).grid(row=self.row,column=0,columnspan=3,sticky='w',pady=3); self.row+=1
    def output_name(self):
        self.snapshot(); d=self.state[self.kind]
        if d['source']: self.vars['dest'][0].set(str(Path(d['source']).with_name(Path(d['source']).stem+SUFFIX[self.kind]+'.'+d['format'])))
    def pick(self,key):
        if key=='dest':
            self.snapshot(); fmt=self.state[self.kind]['format']; p=filedialog.asksaveasfilename(parent=self.root,defaultextension='.'+fmt,filetypes=sorted(FILTERS,key=lambda pair:pair[1]!='*.'+fmt))
            if p:
                ext=Path(p).suffix[1:].lower()
                if ext not in FORMATS: messagebox.showerror(self.t('error'),self.t('invalid'),parent=self.root); return
                self.vars[key][0].set(p); self.vars['format'][0].current(FORMATS.index(ext))
        else:
            p=filedialog.askopenfilename(parent=self.root,filetypes=[('STL','*.stl')]);
            if p:
                self.vars[key][0].set(p)
                if key=='source': self.output_name()
    def start(self,diag):
        if self.busy: return
        self.snapshot(); kind=self.kind; d=self.state[kind].copy()
        try:
            source=d['source'].strip(); dest=d['dest'].strip()
            if not source or (not dest and not diag): raise ValueError('files')
            if not Path(source).is_file() or (kind=='garden' and d['paths'].strip() and not Path(d['paths'].strip()).is_file()): raise ValueError('files')
            a=arguments(kind,d)
            if not diag:
                if Path(dest).suffix[1:].lower() not in FORMATS or Path(dest).suffix[1:].lower()!=d['format']: raise ValueError('invalid')
                outputs=[Path(dest)]
                if kind=='roof' and a['ice'] and a['separate_ice']: outputs.append(Path(dest).with_name(Path(dest).stem+'_ice'+Path(dest).suffix))
                inputs={Path(source).resolve()}
                if a.get('paths'): inputs.add(Path(a['paths']).resolve())
                if any(p.resolve() in inputs for p in outputs): raise ValueError('invalid')
                for p in outputs:
                    if p.exists() and not messagebox.askyesno(self.t('overwrite'),self.t('overwrite')+'\n'+str(p),parent=self.root): return
        except Exception as e: messagebox.showerror(self.t('error'),local_error(e,self.lang),parent=self.root); return
        self.busy=True; self.status.set(self.t('working')); self.progress.start(12)
        for w in (self.go,self.diag,self.back,self.lang_combo): w.configure(state='disabled')
        def worker():
            try: self.q.put((True,diagnose(kind,source,a) if diag else engine(kind).generate(source,dest,**a)))
            except Exception as e: self.q.put((False,e))
        threading.Thread(target=worker,daemon=True).start(); self.root.after(100,lambda:self.poll(kind,d,diag))
    def poll(self,kind,d,diag):
        try: ok,r=self.q.get_nowait()
        except queue.Empty: self.root.after(100,lambda:self.poll(kind,d,diag)); return
        self.busy=False; self.progress.stop(); self.status.set(self.t('done' if ok else 'error'))
        for w in (self.go,self.diag,self.back): w.configure(state='normal')
        self.lang_combo.configure(state='readonly')
        text=report(kind,r,self.lang,d,diag) if ok else local_error(r,self.lang)
        (messagebox.showinfo if ok else messagebox.showerror)(self.t('result' if ok else 'error'),text,parent=self.root)

def main():
    root=tk.Tk(); app=App(root)
    def callback_error(exc_type,exc,tb):
        messagebox.showerror(app.t('error'),local_error(exc,app.lang),parent=root)
    root.report_callback_exception=callback_error
    root.mainloop()

if __name__=='__main__':
    main()
