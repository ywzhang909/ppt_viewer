#!/usr/bin/env python3
"""
已验证的对标文献知识库（2022-2026）

来源：librarian 多代理检索，均经出版商/DOI 交叉验证。
按主题分簇，供 generate_md_reports.py 按学生研究方向注入提示词。
"""

import re

from src.utils.logger import logger

REFERENCE_LIBRARY = {
    "metasurface_imaging": {
        "label": "超表面成像/单像素/计算成像",
        "keywords": [
            "超表面",
            "超构",
            "金属",
            "单像素",
            "压缩感知",
            "单光子",
            "metalens",
            "metasurface",
            "single-pixel",
        ],
        "refs": [
            'Wang, Y., Jin, Q., et al., "Miniaturized Single-Photon Level Computational Complex Field Imaging System via Meta-Optics," Advanced Optical Materials, 2025, 13(32): e01310. DOI: 10.1002/adom.202501310',
            'Shen, Z. et al., "Monocular metasurface camera for passive single-shot 4D imaging," Nature Communications, 2023, 14: 1035. DOI: 10.1038/s41467-023-36812-6',
            'Go, G.-H. et al., "Meta Shack-Hartmann wavefront sensor with large sampling density and large angular field of view: phase imaging of complex objects," Light: Science & Applications, 2024, 13: 187. DOI: 10.1038/s41377-024-01528-9',
        ],
    },
    "spectral_cassi": {
        "label": "光谱成像/CASSI/超表面光谱",
        "keywords": [
            "光谱",
            "CASSI",
            "高光谱",
            "快照",
            "谱",
            "hyperspectral",
            "spectral imaging",
            "色彩",
        ],
        "refs": [
            'Lin, C.-H. et al., "Metasurface-empowered snapshot hyperspectral imaging with convex/deep (CODE) small-data learning theory," Nature Communications, 2023, 14: 6979. DOI: 10.1038/s41467-023-42381-5',
            'Wang, C. et al., "Dual-Channel Switchable Metasurface Filters for Compact Spectral Imaging with Deep Compressive Reconstruction," Nanomaterials, 2023, 13(21): 2854. DOI: 10.3390/nano13212854',
            'Nie, H. et al., "Metasurface-Encoded Single-Pixel Hyperspectral Imaging (MESH)," Advanced Photonics Research, 2025. DOI: 10.1002/adpr.202500181',
            'Zhang, L. et al., "Real-time machine learning-enhanced hyperspectro-polarimetric imaging via an encoding metasurface," Science Advances, 2024, 10(36): eadp5192. DOI: 10.1126/sciadv.adp5192',
        ],
    },
    "polarization": {
        "label": "偏振成像/偏振测量",
        "keywords": [
            "偏振",
            "极化",
            "全斯托克斯",
            "斯托克斯",
            "polarization",
            "polarimetric",
            "Stokes",
        ],
        "refs": [
            'Zuo, J. et al., "Chip-integrated metasurface full-Stokes polarimetric imaging sensor," Light: Science & Applications, 2023, 12: 218. DOI: 10.1038/s41377-023-01260-w',
            'Fan, Q. et al., "Disordered metasurface enabled single-shot full-Stokes polarization imaging leveraging weak dichroism," Nature Communications, 2023, 14: 7180. DOI: 10.1038/s41467-023-42944-6',
            'Li, F.-J. et al., "Meta-grating-lens-based monolithic polarization camera," Science Advances, 2025, 11(43): eadx9886. DOI: 10.1126/sciadv.adx9886',
            'Shen, Z. et al., "Monocular metasurface camera for passive single-shot 4D imaging," Nature Communications, 2023, 14: 1035. DOI: 10.1038/s41467-023-36812-6',
        ],
    },
    "liquid_crystal": {
        "label": "液晶平面光学/光学加密",
        "keywords": [
            "液晶",
            "光取向",
            "加密",
            "全息",
            "liquid crystal",
            "photoalignment",
            "encryption",
            "hologram",
        ],
        "refs": [
            'Li, P. et al., "Multidimensional Multiplexing Liquid Crystal Holograms," Laser & Photonics Reviews, 2024, 18: 2400088. DOI: 10.1002/lpor.202400088',
            'Chen, F. et al., "Multidimensional Multiplexing Nested Optical Encryption of Programmable Holographic Structured Light Based on Photoalignment Liquid Crystal Elements," Laser & Photonics Reviews, 2025, 19(23): e01882. DOI: 10.1002/lpor.202501882',
            'Chen, F. et al., "Photoaligned twisted nematic liquid crystal elements for multi-channel polarization and electro-optical encryption," Journal of Molecular Liquids, 2025, 430: 127752. DOI: 10.1016/j.molliq.2025.127752',
        ],
    },
    "lidar_time_stretch": {
        "label": "时域拉伸/时域放大激光雷达",
        "keywords": [
            "时域拉伸",
            "时域放大",
            "时间透镜",
            "时间拉伸",
            "time-stretch",
            "time-magnified",
            "time lens",
            "temporal",
        ],
        "refs": [
            'Jiang, Y., Karpf, S., & Jalali, B., "Time-stretch LiDAR as a spectrally scanned time-of-flight ranging camera," Nature Photonics, 2020, 14(1): 14-18. DOI: 10.1038/s41566-019-0548-6',
            'Jung, D. et al., "Time-Stretched Interferometric LiDAR with Dispersive Wavenumber-to-Time Range Encoding," Laser & Photonics Reviews, 2025. DOI: 10.1002/lpor.202501673',
            'Ming, H. et al., "Crosstalk-suppressed time-stretch LiDAR enabled by random pulsed lasers for massively parallel 3D detection," Photonics Research, 2026, 14(7): 2876-2889. DOI: 10.1364/PRJ.585808',
            'Wang, Q. et al., "Time-stretch multispectral LiDAR enabled by a supercontinuum laser and a single-point detector," Optics Express, 2025, 33(18): 39068-39080. DOI: 10.1364/OE.569895',
        ],
    },
    "lidar_superoscillatory": {
        "label": "超振荡/超分辨激光雷达",
        "keywords": [
            "超振荡",
            "超分辨",
            "GHz",
            "超快",
            "superoscillatory",
            "super-resolution",
            "gigahertz",
        ],
        "refs": [
            'Li, X. et al., "Sub-Diffraction Limited Single-Photon LiDAR with Optimized Confocal Super-Oscillatory Illumination," Laser & Photonics Reviews, 2025, 19(15). DOI: 10.1002/lpor.202401837',
            'Zang, Z. et al., "Ultrafast parallel single-pixel LiDAR with all-optical spectro-temporal encoding," APL Photonics, 2022, 7(4). DOI: 10.1063/5.0071885',
        ],
    },
    "lidar_scanning": {
        "label": "扫描激光雷达/ROI重配置",
        "keywords": [
            "扫描",
            "LiDAR",
            "激光雷达",
            "变密度",
            "ROI",
            "振镜",
            "MEMS",
            "scanning",
            "beam steering",
        ],
        "refs": [
            'Zhang, Y. et al., "Variable-density scanning strategy and ROI density analysis for high-precision MEMS LiDAR," Applied Optics, 2025, 64(30): 8961-8972. DOI: 10.1364/AO.573123',
            'Guo, X. et al., "Programmable ROI variable density for high-resolution LiDAR using dual-axis scanning," Optics Letters, 2026, 51(13): 3537-3540. DOI: 10.1364/OL.601032',
        ],
    },
    "lidar_single_photon": {
        "label": "单光子/计算激光雷达",
        "keywords": [
            "单光子",
            "计算成像",
            "远距离",
            "45km",
            "single-photon",
            "photon counting",
            "TCSPC",
        ],
        "refs": [
            'Lee, J. et al., "CASPI: collaborative photon processing for active single-photon imaging," Nature Communications, 2023, 14: 3158. DOI: 10.1038/s41467-023-38893-9',
            'Li, Z.-P. et al., "Single-photon computational 3D imaging at 45 km," Photonics Research, 2020, 8(9): 1532-1541. DOI: 10.1364/PRJ.390091',
        ],
    },
    "turbulence": {
        "label": "大气湍流波前感知/图像复原",
        "keywords": [
            "湍流",
            "波前",
            "大气",
            "相位分集",
            "图像复原",
            "turbulence",
            "wavefront",
            "phase diversity",
            "Rytov",
        ],
        "refs": [
            'Martin Jimenez, A. et al., "Single-Shot Phase Diversity Wavefront Sensing in Deep Turbulence via Metasurface Optics," arXiv:2410.18789, 2024 (presented at CLEO AT 2025)',
            'Go, G.-H. et al., "Meta Shack-Hartmann wavefront sensor with large sampling density and large angular field of view," Light: Science & Applications, 2024, 13: 187. DOI: 10.1038/s41377-024-01528-9',
            'You, J. et al., "Atmospheric Turbulence Aberration Correction Based on Deep Learning Wavefront Sensing," Sensors, 2023, 23(22): 9159. DOI: 10.3390/s23229159',
            'Zhang, X. et al., "Imaging Through the Atmosphere Using Turbulence Mitigation Transformer," IEEE Trans. Computational Imaging, 2024, 10: 115-128. DOI: 10.1109/TCI.2024.3354421',
            'Jaiswal, A. et al., "Physics-Driven Turbulence Image Restoration with Stochastic Refinement," Proc. ICCV, 2023, pp. 12170-12181. DOI: 10.1109/ICCV51070.2023.01118',
            'Zhang, X. et al., "Spatio-Temporal Turbulence Mitigation: A Translational Perspective," Proc. CVPR, 2024, pp. 2889-2899. DOI: 10.1109/CVPR52733.2024.00279',
        ],
    },
    "infrared_restoration": {
        "label": "红外湍流抑制/去模糊",
        "keywords": ["红外", "热成像", "去模糊", "deturbulence", "infrared", "thermal"],
        "refs": [
            'Li, L. et al., "Infrared Image Deturbulence Restoration Using Degradation Parameter-Assisted Wide & Deep Learning," arXiv:2305.18708, 2023',
        ],
    },
    "optical_computing": {
        "label": "光学计算/光学神经网络",
        "keywords": [
            "光学计算",
            "光学神经网络",
            "计算成像",
            "衍射",
            "ONN",
            "optical computing",
            "neural network",
            "diffractive",
        ],
        "refs": [
            'Xu, Z. et al., "A multichannel optical computing architecture for advanced machine vision," Light: Science & Applications, 2022, 11: 255. DOI: 10.1038/s41377-022-00945-y',
            'Fu, T. et al., "Photonic machine learning with on-chip diffractive optics," Nature Communications, 2023, 14: 70. DOI: 10.1038/s41467-022-35772-7',
            'Zhu, H. H. et al., "Space-efficient optical computing with an integrated chip diffractive neural network," Nature Communications, 2022, 13: 1044. DOI: 10.1038/s41467-022-28702-0',
        ],
    },
    "beam_shaping": {
        "label": "激光光束整形/矢量光场/无线传能",
        "keywords": [
            "光束整形",
            "矢量光场",
            "传能",
            "无线传能",
            "柱矢量",
            "beam shaping",
            "vector beam",
            "power beaming",
            "光场调控",
        ],
        "refs": [
            'Butow, J. et al., "Generating free-space structured light with programmable integrated photonics," Nature Photonics, 2024, 18: 243-249. DOI: 10.1038/s41566-023-01354-2',
            'Yu, Y. et al., "640 Gbit/s FSO turbulence-resilient field trial utilizing the cylindrical vector beam," Optics Letters, 2025, 50(2): 237-240. DOI: 10.1364/OL.541577',
            'Wang, Y. et al., "Organic laser power converter for efficient wireless micro power transfer," Nature Communications, 2023, 14: 5511. DOI: 10.1038/s41467-023-41270-1',
            'Miyamoto, M. et al., "Optical Wireless Power Transmission Using a GaInP Power Converter Cell under High-Power 635 nm Laser Irradiation of 53.5 W/cm2," Energies, 2022, 15(10): 3690. DOI: 10.3390/en15103690',
        ],
    },
    "laser_power": {
        "label": "激光功率稳定/测量",
        "keywords": [
            "功率稳定",
            "功率测量",
            "刀口",
            "功率计",
            "power stabilization",
            "power measurement",
            "knife-edge",
            "大功率",
        ],
        "refs": [
            'Li, E. et al., "Laser power stabilization using conservation law in acoustic optic modulator," Scientific Reports, 2025, 15: 29254. DOI: 10.1038/s41598-025-14965-2',
            'Jauregui, C. et al., "Pump-modulation-induced beam stabilization in high-power fiber laser systems above the mode instability threshold," Optics Express, 2018, 26(8): 10691-10704. DOI: 10.1364/OE.26.010691',
            'Svelto, C. et al., "Uncertainty Evaluation in Knife-Edge Laser Spot-Size Measurements for Industrial Applications," Proc. MetroXRAINE, 2023, pp. 335-340. DOI: 10.1109/MetroXRAINE58569.2023.10405731',
        ],
    },
}

# 湍流感知领域已知核心文献（王海清 PPT 中已有的对标文献，保留补充）
TURBULENCE_CORE_REFS = [
    "Nature Photonics, 2025, 19(12): 1315-1321 (空间-偏振复用超表面8幅离焦光斑湍流波前传感, Rytov 0.25-0.6, 401.6 Hz)",
    "Nature Photonics, 2024, 18(9): 935-943 (光场大视场波前传感, 清华戴琼海组, 1100′′视场, RMSE 109.84 nm, SSIM=0.964, 30 Hz)",
    "Nature CS, 2023, 3(8): 687-699 (单目热红外湍流强度场反演+图像抑制, 北航白相志组, Cn2 2D 投影, PSNR提升2dB)",
    "Chinese Optics Letters, 2023, 21(6): 060101 (畸变光栅正负离焦图像+AM-EffNet, RMSE达0.04lambda)",
    "Optics and Lasers in Engineering, 2025, 195: 109355 (扩展物体长短曝光无信标光波前重建与闭环补偿)",
]


def select_references(ppt_text: str, max_per_group: int = 4) -> list:
    """
    根据 PPT 内容关键词，选择匹配的文献引用
    """
    selected = []
    matched_groups = []

    for group_key, group in REFERENCE_LIBRARY.items():
        score = 0
        for kw in group["keywords"]:
            score += len(re.findall(kw, ppt_text, re.IGNORECASE))
        if score > 0:
            matched_groups.append((group_key, group, score))

    if not matched_groups:
        logger.debug("select_references: no matched groups")
        return []

    matched_groups.sort(key=lambda x: -x[2])
    top_groups = matched_groups[:3]
    logger.debug(
        "select_references: matched_groups={}, top_groups={}",
        [g[0] for g in matched_groups],
        [g[0] for g in top_groups],
    )

    for _, group, _ in top_groups:
        refs = group["refs"][:max_per_group]
        for ref in refs:
            if ref not in selected:
                selected.append(ref)

    logger.debug("select_references: selected {} refs", len(selected))
    return selected


def format_reference_block(selected_refs: list) -> str:
    """将文献列表格式化为提示词注入块"""
    if not selected_refs:
        return ""
    lines = ["## 可参考的真实对标文献（已由系统验证，请引用真实作者/期刊/年份，不要虚构）", ""]
    for i, ref in enumerate(selected_refs, 1):
        lines.append(f"{i}. {ref}")
    return "\n".join(lines)


def format_retrieved_block(selected_refs: list) -> str:
    """将检索获得的文献列表格式化为提示词注入块（明确标注来源为系统检索）"""
    if not selected_refs:
        logger.debug("format_retrieved_block: empty selected_refs")
        return ""
    lines = [
        "## 【系统检索获得】补充文献（非学生自引，由文献库按主题检索获得，报告附件一须单独列为"
        "'检索补充文献表'并标注来源）",
        "",
    ]
    for i, ref in enumerate(selected_refs, 1):
        lines.append(f"{i}. {ref}")
    logger.debug("format_retrieved_block: {} refs", len(selected_refs))
    return "\n".join(lines)


if __name__ == "__main__":
    sample = "基于超表面的偏振成像与湍流波前感知，结合深度学习图像复原"
    refs = select_references(sample)
    print(format_reference_block(refs))
