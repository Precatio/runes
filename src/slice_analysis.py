import numpy as np
import trimesh
import os

DEFAULT_WINDOW_MM = 25.0


def raw_profile(x, z, digits: int = 4) -> dict:
    """Rå tvärsnittsprofil (x, z i mm) för lagring, så att snittet kan räknas om med senare metoder."""
    return {"x": [round(float(v), digits) for v in x], "z": [round(float(v), digits) for v in z]}


def section_points(triangles: np.ndarray, plane_origin, plane_normal) -> np.ndarray:
    """Skärningspunkter mellan ett plan och trianglar (k, 3, 3): ändpunkterna för varje snittsegment."""
    d = (triangles - plane_origin) @ plane_normal  # (k, 3) signed distances
    pts = []
    for i, j in ((0, 1), (1, 2), (2, 0)):
        di, dj = d[:, i], d[:, j]
        cross = (di * dj) < 0
        if cross.any():
            t = di[cross] / (di[cross] - dj[cross])
            pi, pj = triangles[cross, i], triangles[cross, j]
            pts.append(pi + t[:, None] * (pj - pi))
    if not pts:
        return np.empty((0, 3))
    # Adjacent triangles share edges, so each point appears twice
    return np.unique(np.round(np.vstack(pts), 6), axis=0)


def extract_2d_profile_from_mesh(mesh, plane_origin, groove_direction, up_vector, window_mm=DEFAULT_WINDOW_MM,
                                 face_tree=None):
    """Tvärsnittsprofil genom spåret.

    Bara punkter inom ±window_mm från mätpunkten (i sidled och höjdled) tas med. Utan fönstret
    skulle snittet genom en sluten skanning även innehålla stenens baksida och kanter.
    Med face_tree (KD-träd över triangelcentra) snittas bara närliggande trianglar, vilket ger
    samma resultat men går mycket snabbare på stora skanningar."""
    N = groove_direction / np.linalg.norm(groove_direction)
    Z_dir = up_vector / np.linalg.norm(up_vector)
    X_dir = np.cross(N, Z_dir)
    X_dir = X_dir / np.linalg.norm(X_dir)
    Z_dir = np.cross(X_dir, N)
    plane_origin = np.asarray(plane_origin, dtype=float)

    if face_tree is not None and window_mm:
        idx = face_tree.query_ball_point(plane_origin, window_mm * 1.5 + 2.0)
        points_3d = section_points(mesh.vertices[mesh.faces[idx]], plane_origin, N) if idx else np.empty((0, 3))
    else:
        slice_path = mesh.section(plane_origin=plane_origin, plane_normal=N)
        points_3d = slice_path.vertices if slice_path is not None else np.empty((0, 3))
    if len(points_3d) < 4:
        raise ValueError("Ogiltigt snitt.")

    relative_points = points_3d - plane_origin
    x_2d = np.dot(relative_points, X_dir)
    z_2d = np.dot(relative_points, Z_dir)

    if window_mm:
        keep = (np.abs(x_2d) <= window_mm) & (np.abs(z_2d) <= window_mm)
        x_2d, z_2d = x_2d[keep], z_2d[keep]
        if len(x_2d) < 4:
            raise ValueError("För få punkter i snittet nära mätpunkten.")

    sort_idx = np.argsort(x_2d)
    return x_2d[sort_idx], z_2d[sort_idx]

WALL_BAND = (0.2, 0.8)


def _wall_band(xw, zw, z_bottom, z_top):
    """Väggpunkter mellan 20 % och 80 % av höjden från botten till spårkanten (minst tre punkter)."""
    span = z_top - z_bottom
    if span <= 0:
        return xw, zw
    lo, hi = z_bottom + WALL_BAND[0] * span, z_bottom + WALL_BAND[1] * span
    keep = (zw >= lo) & (zw <= hi)
    return (xw[keep], zw[keep]) if keep.sum() >= 3 else (xw, zw)


# Profilen räknas om till jämnt punktavstånd innan den mäts, och alla fönster anges i millimeter. Annars beror
# måtten på skanningens punkttäthet: fem punkter är 1,6 mm på en tät skanning och 5,5 mm på en gles.
PROFILE_STEP_MM = 0.05  # finer than any scan, so resampling loses nothing
SMOOTH_MM = 1.0         # glidande medel för att hitta botten och axlar
SHOULDER_MIN_MM = 1.0   # axlar närmare botten än så räknas som missade ...
SHOULDER_FALLBACK_MM = 3.0  # ... och sätts då så här långt från botten
RIM_MM = 0.8            # spårkanten söks så här långt utanför axeln
BOTTOM_FIT_MM = 1.0     # bottenradien anpassas inom ± så här långt från botten


def resample_profile(x, z, step_mm: float = PROFILE_STEP_MM, harmonize_mm: float | None = None):
    """Profilen med jämnt punktavstånd (linjär interpolation; punkter med samma x slås ihop). Med harmonize_mm
    jämnas profilen ut med ett gaussfilter med den standardavvikelsen, så att skanningar med olika punkttäthet får
    samma effektiva upplösning (välj minst den glesaste skanningens punktavstånd)."""
    x = np.asarray(x, dtype=float)
    z = np.asarray(z, dtype=float)
    order = np.argsort(x)
    x, z = x[order], z[order]
    ux, inv = np.unique(np.round(x, 6), return_inverse=True)
    uz = np.bincount(inv, weights=z) / np.bincount(inv)
    if len(ux) < 4:
        raise ValueError("För få punkter i snittet.")
    xr = np.arange(ux[0], ux[-1] + step_mm / 2, step_mm)
    zr = np.interp(xr, ux, uz)
    if harmonize_mm:
        from scipy.ndimage import gaussian_filter1d
        zr = gaussian_filter1d(zr, harmonize_mm / step_mm, mode="nearest")
    return xr, zr


def point_spacing(x) -> float:
    """Medianavståndet mellan profilens punkter (mm) – ett mått på skanningens upplösning i snittet."""
    d = np.diff(np.unique(np.round(np.asarray(x, dtype=float), 6)))
    return float(np.median(d)) if len(d) else float("nan")


def calculate_v_angle(x, z, harmonize_mm: float | None = None):
    spacing = point_spacing(x)
    x, z = resample_profile(x, z, harmonize_mm=harmonize_mm)
    n_mm = lambda mm: max(1, int(round(mm / PROFILE_STEP_MM)))  # noqa: E731
    # Använd lätt utjämning för att hitta en mer stabil apex och axlar
    k = n_mm(SMOOTH_MM)
    z_smooth = np.convolve(np.pad(z, (k // 2, k - 1 - k // 2), mode="edge"), np.ones(k) / k, mode="valid")

    # Planjustering mot den lokala stenytan (groove-8): när profilens ytterkanter utgör en lutande
    # stenyta (inte en ren V-profil utan stenyta) roteras profilen kring x = 0 så att stenytan blir vågrät.
    # Medelvärdet av ytterkanternas egna lutningar (inte sekanten mellan kanterna) fångar lokal lutning
    # och upphäver svag välvning utan att dölja höjdsprång (avflagningar/sprickavsatser).
    n = len(x)
    tilt_rad = 0.0
    m_edge = max(5, int(0.22 * n))
    if n >= 24 and 2 * m_edge < n - 4:
        l_idx = np.arange(0, m_edge)
        r_idx = np.arange(n - m_edge, n)
        l_top = l_idx[z_smooth[l_idx] >= np.median(z_smooth[l_idx])]
        r_top = r_idx[z_smooth[r_idx] >= np.median(z_smooth[r_idx])]
        li = l_top if len(l_top) >= 4 else l_idx
        ri = r_top if len(r_top) >= 4 else r_idx
        sl_l = float(np.polyfit(x[li], z_smooth[li], 1)[0])
        sl_r = float(np.polyfit(x[ri], z_smooth[ri], 1)[0])
        # Bara när ytterkanterna inte själva är två branta motsatta V-väggar och lutar ungefär lika
        if not (sl_l < -0.35 and sl_r > 0.35) and abs(sl_l - sl_r) < 0.55:
            tilt_slope = 0.5 * (sl_l + sl_r)
            tilt_rad = float(np.clip(np.arctan(tilt_slope), -np.radians(35.0), np.radians(35.0)))
            if abs(tilt_rad) > 1e-4:
                ct, st = float(np.cos(tilt_rad)), float(np.sin(tilt_rad))
                z0 = float(np.interp(0.0, x, z_smooth))
                xr = x * ct + (z - z0) * st
                zr = -x * st + (z - z0) * ct + z0
                order = np.argsort(xr)
                x, z = xr[order], zr[order]
                z_smooth = np.convolve(np.pad(z, (k // 2, k - 1 - k // 2), mode="edge"),
                                       np.ones(k) / k, mode="valid")

    # Sök apex i profilens inre del (70 %) så att en fallande stenkant i fönstrets ytterkant inte lurar botten
    lo_c, hi_c = int(0.15 * n), int(0.85 * n)
    apex_idx = (lo_c + int(np.argmin(z_smooth[lo_c:hi_c]))) if hi_c > lo_c + 4 else int(np.argmin(z_smooth))

    # Beräkna derivatan (lutningen) för att hitta när plan stenyta börjar
    dz = np.gradient(z_smooth, x)
    slope_threshold = 0.15

    # Axlarna: där profilen planar ut, men först när den nått minst halvvägs upp mot stenytan på den sidan.
    # Annars hittas den utjämnade botten (och en flat spårbotten) i stället för spårkanten.
    z_bottom_s = z_smooth[apex_idx]
    left_top = z_bottom_s + 0.5 * (np.max(z_smooth[:apex_idx + 1]) - z_bottom_s)
    right_top = z_bottom_s + 0.5 * (np.max(z_smooth[apex_idx:]) - z_bottom_s)

    # Hitta vänster axel
    left_shoulder = 0
    for i in range(apex_idx - 1, -1, -1):
        if abs(dz[i]) < slope_threshold and z_smooth[i] >= left_top:
            left_shoulder = i
            break

    # Hitta höger axel
    right_shoulder = n - 1
    for i in range(apex_idx + 1, n):
        if abs(dz[i]) < slope_threshold and z_smooth[i] >= right_top:
            right_shoulder = i
            break

    # Fallback om axlarna hamnar för nära apex
    if apex_idx - left_shoulder < n_mm(SHOULDER_MIN_MM):
        left_shoulder = max(0, apex_idx - n_mm(SHOULDER_FALLBACK_MM))
    if right_shoulder - apex_idx < n_mm(SHOULDER_MIN_MM):
        right_shoulder = min(n - 1, apex_idx + n_mm(SHOULDER_FALLBACK_MM))

    x_left, z_left = x[left_shoulder:apex_idx], z[left_shoulder:apex_idx]
    x_right, z_right = x[apex_idx + 1:right_shoulder + 1], z[apex_idx + 1:right_shoulder + 1]

    # Om arrayerna är tomma pga konstiga snitt, fallback till original
    if len(x_left) < 2 or len(x_right) < 2:
        x_left, z_left = x[:apex_idx], z[:apex_idx]
        x_right, z_right = x[apex_idx + 1:], z[apex_idx + 1:]
        left_shoulder, right_shoulder = 0, n - 1

    # Anpassa väggarna bara mellan 20 % och 80 % av spårdjupet: den rundade botten och
    # spårkanten (läppen) planar annars ut väggarna och ger för stor vinkel (metod groove-3).
    z_bottom = z[apex_idx]
    x_left, z_left = _wall_band(x_left, z_left, z_bottom, z[left_shoulder])
    x_right, z_right = _wall_band(x_right, z_right, z_bottom, z[right_shoulder])

    from scipy.stats import linregress  # here, not at the top: scipy.stats takes about a second to import
    res_left = linregress(x_left, z_left)
    res_right = linregress(x_right, z_right)

    k1, k2 = res_left.slope, res_right.slope
    # Väggarnas riktningar ut från apex: vänster vägg mot -x, höger mot +x.
    # (Med båda vektorerna mot +x blir resultatet supplementvinkeln, 180° - V.)
    v1, v2 = np.array([-1, -k1]), np.array([1, k2])

    cos_theta = np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2))
    cos_theta = np.clip(cos_theta, -1.0, 1.0)

    # Bredd och djup relativt spårkanternas korda (groove-8): minskar känslighet för lokal lutning och ojämn kant
    rim_left = float(np.max(z[max(0, left_shoulder - n_mm(RIM_MM)):left_shoulder + 1]))
    rim_right = float(np.max(z[right_shoulder:min(n, right_shoulder + n_mm(RIM_MM) + 1)]))
    dx_rim = max(float(x[right_shoulder] - x[left_shoulder]), 1e-6)
    t_apex = float(np.clip((x[apex_idx] - x[left_shoulder]) / dx_rim, 0.0, 1.0))
    rim_at_apex = rim_left + t_apex * (rim_right - rim_left)
    z_min_groove = float(np.min(z[left_shoulder:right_shoulder + 1]))
    depth = max(0.0, rim_at_apex - z_min_groove)
    rim_step_ratio = abs(rim_left - rim_right) / max(depth, 1e-6)
    rim = 0.5 * (rim_left + rim_right)
    valid_walls = bool(k1 < 0 < k2)
    if valid_walls:
        width = abs((rim - res_right.intercept) / k2 - (rim - res_left.intercept) / k1)
    else:
        width = abs(float(x[right_shoulder] - x[left_shoulder]))
    dw_ratio = depth / width if width > 0 else 0.0

    # Profilform (groove-8): fyllnadsgrad Area/(bredd*djup) (~0.50 för V-spår, ~0.70–0.78 för U-spår)
    # och breddkvot w_75/w_25 (skiljer spetsigt från rundat verktyg oberoende av skala och punkttäthet)
    seg_x = x[left_shoulder:right_shoulder + 1]
    seg_z = z[left_shoulder:right_shoulder + 1]
    chord = rim_left + (seg_x - x[left_shoulder]) / dx_rim * (rim_right - rim_left)
    below = np.maximum(0.0, chord - seg_z)
    area = float(np.trapezoid(below, seg_x)) if len(seg_x) >= 2 else 0.0
    fullness = float(np.clip(area / (width * depth), 0.0, 1.5)) if (width > 0 and depth > 0) else float("nan")

    def _width_at(frac: float) -> float:
        idx_b = np.nonzero(below >= frac * depth)[0]
        return float(seg_x[idx_b[-1]] - seg_x[idx_b[0]]) if len(idx_b) >= 2 else float("nan")

    w25, w75 = _width_at(0.25), _width_at(0.75)
    width_ratio = float(w75 / w25) if (np.isfinite(w25) and w25 > 0 and np.isfinite(w75)) else float("nan")

    # Calculate R_b (Bottenradie) using centred parabolic fit over adaptive bottom window (positive curvature only)
    fit_half = min(BOTTOM_FIT_MM, max(0.4, 0.30 * width)) if width > 0 else BOTTOM_FIT_MM
    apex_pts_idx = slice(max(0, apex_idx - n_mm(fit_half)), min(n, apex_idx + n_mm(fit_half) + 1))
    x_apex, z_apex = x[apex_pts_idx], z[apex_pts_idx]
    if len(x_apex) >= 3:
        p = np.polyfit(x_apex - x[apex_idx], z_apex, 2)
        a = float(p[0])
        Rb = min(25.0, 1.0 / (2.0 * a)) if a > 1e-4 else 0.0
    else:
        Rb = 0.0

    # Calculate Ytråhet (R_a) as mean absolute deviation from linear fits
    z_fit_left = k1 * x_left + res_left.intercept
    Ra_left = np.mean(np.abs(z_left - z_fit_left)) if len(z_left) > 0 else 0.0
    z_fit_right = k2 * x_right + res_right.intercept
    Ra_right = np.mean(np.abs(z_right - z_fit_right)) if len(z_right) > 0 else 0.0
    Ra = (Ra_left + Ra_right) / 2.0

    asym_signed = (float(np.degrees(np.arctan(abs(1.0 / k2))) - np.degrees(np.arctan(abs(1.0 / k1))))
                   if (k1 != 0 and k2 != 0) else float("nan"))

    return {
        "apex_vinkel_deg": float(np.degrees(np.arccos(cos_theta))),
        "asymmetri_deg": float(abs(asym_signed)) if np.isfinite(asym_signed) else float("nan"),
        "asymmetri_riktad_deg": asym_signed,
        "spårdjup_mm": float(depth),
        "spårbredd_mm": float(width),
        "djup_bredd_kvot": float(dw_ratio),
        "bottenradie_mm": float(Rb),
        "ytråhet_mm": float(Ra),
        "fyllnadsgrad": fullness,
        "breddkvot_75_25": width_ratio,
        "rim_step_ratio": float(rim_step_ratio),
        "surface_tilt_deg": float(np.degrees(tilt_rad)),
        "valid_walls": valid_walls,
        "fit_r2": float(min(res_left.rvalue ** 2, res_right.rvalue ** 2)),
        "point_spacing_mm": spacing,
        "x": x, "z": z,  # the resampled profile that the indices below refer to
        "fit_left": (res_left.slope, res_left.intercept),
        "fit_right": (res_right.slope, res_right.intercept),
        "apex_idx": apex_idx,
        "left_shoulder": left_shoulder,
        "right_shoulder": right_shoulder,
    }

def plot_profile(x, z, analysis_results, output_path):
    # The indices refer to the resampled profile
    x, z = analysis_results.get("x", x), analysis_results.get("z", z)
    # Only here (the demo below): pyplot takes a third of a second to import and would pick a GUI backend, which is not
    # safe in the server's threads
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.figure(figsize=(8, 6))
    plt.plot(x, z, 'k.', label='Uppmätt data')
    
    apex_idx = analysis_results["apex_idx"]
    left_shoulder = analysis_results.get("left_shoulder", 0)
    right_shoulder = analysis_results.get("right_shoulder", len(x)-1)
    
    x_left = x[left_shoulder:apex_idx]
    x_right = x[apex_idx+1:right_shoulder]
    
    k1, m1 = analysis_results["fit_left"]
    k2, m2 = analysis_results["fit_right"]
    
    # Mark shoulders
    plt.plot(x[left_shoulder], z[left_shoulder], 'go', label='Vänster axel (ROI)')
    plt.plot(x[right_shoulder], z[right_shoulder], 'go', label='Höger axel (ROI)')
    
    plt.plot(x_left, k1 * x_left + m1, 'r-', label='Linjär anpassning (vänster)')
    plt.plot(x_right, k2 * x_right + m2, 'b-', label='Linjär anpassning (höger)')
    
    plt.title(f'V-spåranalys\\nVinkel: {analysis_results["apex_vinkel_deg"]:.1f}°, Asymmetri: {analysis_results["asymmetri_deg"]:.1f}°')
    plt.xlabel('X (mm)')
    plt.ylabel('Z (mm)')
    plt.legend()
    plt.grid(True)
    plt.axis('equal')
    
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    plt.savefig(output_path, dpi=300)
    plt.close()

def create_mock_v_groove_mesh():
    x = np.linspace(-10, 10, 50)
    y = np.linspace(-10, 10, 50)
    X, Y = np.meshgrid(x, y)
    
    # Skapa V-formen med lite asymmetri
    Z = np.where(X < 0, -1.5 * X, 1.2 * X)
    
    vertices = np.column_stack((X.flatten(), Y.flatten(), Z.flatten()))
    
    faces = []
    for i in range(49):
        for j in range(49):
            idx = i * 50 + j
            faces.append([idx, idx + 1, idx + 50])
            faces.append([idx + 1, idx + 51, idx + 50])
            
    return trimesh.Trimesh(vertices=vertices, faces=faces)

def find_auto_slice(mesh, click_point, radius=5.0):
    from scipy.spatial import cKDTree
    
    kdtree = cKDTree(mesh.vertices)
    indices = kdtree.query_ball_point(click_point, radius)
    local_verts = mesh.vertices[indices]
    
    if len(local_verts) < 10:
        return None, None
        
    centered_verts = local_verts - np.mean(local_verts, axis=0)
    cov = np.cov(centered_verts.T)
    eigenvalues, eigenvectors = np.linalg.eigh(cov)
    
    normal = eigenvectors[:, 0]
    groove_dir = eigenvectors[:, 2]
    
    cross_dir = np.cross(groove_dir, normal)
    cross_dir = cross_dir / np.linalg.norm(cross_dir)
    
    p1 = click_point + cross_dir * (radius * 1.5)
    p2 = click_point - cross_dir * (radius * 1.5)
    
    return p1.tolist(), p2.tolist()

def snap_path_to_bottom(mesh, path_points, up_vector, search_radius=3.0, vertex_tree=None):
    from scipy.spatial import cKDTree
    snapped = []
    up_vector = np.array(up_vector)
    up_vector = up_vector / np.linalg.norm(up_vector)
    
    kdtree = vertex_tree or cKDTree(mesh.vertices)
    for p in path_points:
        indices = kdtree.query_ball_point(p, r=search_radius)
        if len(indices) == 0:
            snapped.append(p)
        else:
            local_verts = mesh.vertices[indices]
            z_vals = np.dot(local_verts, up_vector)
            lowest = local_verts[np.argmin(z_vals)]
            snapped.append(lowest.tolist())
            
    # Simple moving average to smooth the snapped path
    if len(snapped) >= 3:
        arr = np.array(snapped)
        smoothed = np.copy(arr)
        for i in range(1, len(arr)-1):
            smoothed[i] = (arr[i-1] + arr[i] + arr[i+1]) / 3.0
        snapped = smoothed.tolist()
            
    return snapped

def analyze_path(mesh, path_points, up_vector, window_mm=DEFAULT_WINDOW_MM, face_tree=None):
    if len(path_points) < 2:
        raise ValueError("Bananalys kräver minst 2 punkter.")
        
    path_points = np.array(path_points)
    up_vector = np.array(up_vector)
    up_vector = up_vector / np.linalg.norm(up_vector)
    
    # Calculate tangents
    tangents = np.zeros_like(path_points)
    tangents[0] = path_points[1] - path_points[0]
    tangents[-1] = path_points[-1] - path_points[-2]
    if len(path_points) > 2:
        tangents[1:-1] = path_points[2:] - path_points[:-2]
        
    results_list = []
    profiles = []
    frames = []
    plot_data_list = []
    distances = []
    depths = []
    current_distance = 0.0
    
    for i in range(len(path_points)):
        p = path_points[i]
        t = tangents[i]
        t = t / (np.linalg.norm(t) + 1e-9)
        
        # Beräkna avstånd från förra punkten
        if i > 0:
            current_distance += np.linalg.norm(path_points[i] - path_points[i-1])
            
        try:
            x_2d, z_2d = extract_2d_profile_from_mesh(mesh, p, t, up_vector, window_mm=window_mm, face_tree=face_tree)
            res = calculate_v_angle(x_2d, z_2d)
            if np.isfinite(res["apex_vinkel_deg"]) and np.isfinite(res["fit_r2"]) and res["apex_vinkel_deg"] > 0:
                results_list.append(res)
                profiles.append((x_2d, z_2d))
                frames.append((p, t))
                distances.append(current_distance)
                depths.append(res["spårdjup_mm"])
                # Keep the first valid one for plotting purposes
                if len(plot_data_list) == 0:
                    plot_data_list.append({"x": x_2d.tolist(), "z": z_2d.tolist()})
        except Exception:
            continue
            
    if len(results_list) == 0:
        raise ValueError("Kunde inte extrahera några giltiga tvärsnitt längs banan.")
        
    # Average the results
    avg_results = {
        "apex_vinkel_deg": np.mean([r["apex_vinkel_deg"] for r in results_list]),
        "asymmetri_deg": np.mean([r["asymmetri_deg"] for r in results_list]),
        "spårdjup_mm": np.mean([r["spårdjup_mm"] for r in results_list]),
        "spårbredd_mm": np.mean([r["spårbredd_mm"] for r in results_list]),
        "djup_bredd_kvot": np.mean([r["djup_bredd_kvot"] for r in results_list]),
        "bottenradie_mm": np.mean([r["bottenradie_mm"] for r in results_list]),
        "ytråhet_mm": np.mean([r["ytråhet_mm"] for r in results_list]),
        "troligt_verktyg": "" # Låter threed.py bestämma verktyg utifrån vinkeln
    }
    
    depth_profile = {
        "distances": distances,
        "depths": depths
    }

    slices = [
        {**{k: float(r[k]) for k in ("apex_vinkel_deg", "asymmetri_deg", "spårdjup_mm", "spårbredd_mm",
                                     "djup_bredd_kvot", "bottenradie_mm", "ytråhet_mm")},
         "position_mm": float(dist), "fit_r2": float(r["fit_r2"]), "profile": raw_profile(*prof),
         "point": [float(v) for v in pt], "direction": [float(v) for v in tg], "up": [float(v) for v in up_vector]}
        for r, dist, prof, (pt, tg) in zip(results_list, distances, profiles, frames, strict=False)
    ]

    return avg_results, plot_data_list[0] if len(plot_data_list) > 0 else None, depth_profile, slices

if __name__ == "__main__":
    print("Testar Modul för 3D-snittning och V-spåranalys...")
    
    mesh = create_mock_v_groove_mesh()
    
    plane_origin = [0, 0, 0]
    groove_direction = [0, 1, 0]
    up_vector = [0, 0, 1]
    
    x_2d, z_2d = extract_2d_profile_from_mesh(mesh, plane_origin, groove_direction, up_vector)
    
    # Lägg till lite brus för realism
    z_2d += np.random.normal(0, 0.1, size=z_2d.shape)
    
    results = calculate_v_angle(x_2d, z_2d)
    
    print(f"Resultat: Vinkel = {results['apex_vinkel_deg']:.2f} grader, Djup = {results['spårdjup_mm']:.2f} mm")
    
    # Vi sparar output direkt i rotmappen för att scriptet convert_to_cmyk ska hitta det om vi pekar på det
    plot_path = os.path.join(os.path.dirname(__file__), "..", "v_groove_plot.pdf")
    plot_profile(x_2d, z_2d, results, plot_path)
    print(f"Plot sparad till: {plot_path}")
