# GridGuardAi Data Review (`D:\GridGuardAi\data`)

- **Total Files**: `320` | **Unique Header Schemas**: `42`
- **Empty Leaf Folders**: `data\reference\equipment_specs\battery`

> Identical column headers shared across multiple files are listed **once**, followed by all file locations.

## 1. (CSV) — 2 file(s)

**Locations:**
- `data\raw\demand\corrected_daily_energy_met_MU.csv`
- `data\raw\demand\corrected_peak_met_MW.csv`

**Header Columns** (`CSV`, delimiter `,`, `40` columns):
```text
Date, Andaman and Nicobar Islands, Andhra Pradesh, Arunachal Pradesh, Assam, Bihar, Chandigarh, Chhattisgarh, Dadra and Nagar Haveli, Daman and Diu, Delhi, Goa, Gujarat, Haryana, Himachal Pradesh, Jammu and Kashmir, Jharkhand, Karnataka, Kerala, Lakshadweep, Madhya Pradesh, Maharashtra, Manipur, Meghalaya, Mizoram, Nagaland, Odisha, Puducherry, Punjab, Rajasthan, Sikkim, Tamil Nadu, Telangana, Tripura, Uttar Pradesh, Uttarakhand, West Bengal, AMNSIL, Damodar Valley Corporation, Total
```

## 2. (XLSX) — 25 file(s)

**Locations:**
- `data\raw\demand\Electricity Demand, Solar and Wind Generation Data\Electricity Demand, Solar and Wind Generation Data\` (25 files): `April 2022.xlsx`, `April 2023.xlsx`, `August 2022.xlsx`, `August 2023.xlsx`, `December 2021.xlsx`, `December 2022.xlsx`, `December 2023.xlsx`, `February 2022.xlsx`, `January 2022.xlsx`, `January 2023.xlsx`, `July 2022.xlsx`, `July 2023.xlsx`, `June 2022.xlsx`, `June 2023.xlsx`, `March 2022.xlsx`, `March 2023.xlsx`, `May 2022.xlsx`, `November 2021.xlsx`, `November 2022.xlsx`, `Novemeber 2023.xlsx`, `October 2021.xlsx`, `October 2022.xlsx`, `October 2023.xlsx`, `September 2022.xlsx`, `September 2023.xlsx`

**Header Columns — Sheet `Sheet1`** (`15` columns):
```text
Time, TOTAL_THM_ONLY|P, TOTAL_NLDC_HYD|P, TOTAL_NLDC_GAS|P, TOTAL_NLDC_NPC|P, ALL_INDIA_WIND|P, ALL_IND_SOLAR|P, Solar, Solar+Wind, Total, NLDC_DEMAND|P, INTRA_SYSTEM_INTERTIA|P, ER_Total_Inertia|P, SYS_IN|P, SPARE 05
```
**Header Columns — Sheet `Sheet2`** (`2` columns):
```text
Time, Solar+Wind
```

## 3. (XLSX) — 2 file(s)

**Locations:**
- `data\raw\demand\Electricity Demand, Solar and Wind Generation Data\Electricity Demand, Solar and Wind Generation Data\February 2023.xlsx`
- `data\raw\demand\Electricity Demand, Solar and Wind Generation Data\Electricity Demand, Solar and Wind Generation Data\May 2023.xlsx`

**Header Columns — Sheet `Sheet1`** (`15` columns):
```text
Time, TOTAL_THM_ONLY|P, TOTAL_NLDC_HYD|P, TOTAL_NLDC_GAS|P, TOTAL_NLDC_NPC|P, ALL_INDIA_WIND|P, ALL_IND_SOLAR|P, Solar, Wind+Solar, Total, NLDC_DEMAND|P, INTRA_SYSTEM_INTERTIA|P, ER_Total_Inertia|P, SYS_IN|P, SPARE 05
```
**Header Columns — Sheet `Sheet2`** (`2` columns):
```text
Time, Wind+Solar
```

## 4. (XLSX) — 1 file(s)

**Locations:**
- `data\raw\demand\Electricity Demand, Solar and Wind Generation Data\Electricity Demand, Solar and Wind Generation Data\January 2024- June 2025.xlsx`

**Header Columns — Sheet `Report`** (`5` columns):
```text
Timestamp, Demand (MW), Wind (MW), Solar (MW), Total Generation (MW)
```

## 5. (XLSX) — 1 file(s)

**Locations:**
- `data\raw\demand\Electricity Demand, Solar and Wind Generation Data\Electricity Demand, Solar and Wind Generation Data\September 2021.xlsx`

**Header Columns — Sheet `Sheet1`** (`15` columns):
```text
Time, TOTAL_THM_ONLY|P, TOTAL_NLDC_HYD|P, TOTAL_NLDC_GAS|P, TOTAL_NLDC_NPC|P, ALL_INDIA_WIND|P, ALL_IND_SOLAR|P, Solar, Solar+Wind, Total, NLDC_DEMAND|P, INTRA_SYSTEM_INTERTIA|P, ER_Total_Inertia|P, SYS_IN|P, SPARE 05
```
**Header Columns — Sheet `Sheet2`** (`3` columns):
```text
Time, Solar+Wind, Every Hourly Timestamps
```

## 6. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\Coordinates.csv`

**Header Columns** (`CSV`, delimiter `;`, `5` columns):
```text
id, x, y, subnet, voltLvl
```

## 7. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\DCLineType.csv`

**Header Columns** (`CSV`, delimiter `;`, `9` columns):
```text
id, pDCLine, relPLosses, fixPLosses, pMax, qMinA, qMinB, qMaxA, qMaxB
```

## 8. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\ExternalNet.csv`

**Header Columns** (`CSV`, delimiter `;`, `13` columns):
```text
id, node, calc_type, dspf, pExtNet, qExtNet, pWardShunt, qWardShunt, rXWard, xXWard, vmXWard, subnet, voltLvl
```

## 9. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\Line.csv`

**Header Columns** (`CSV`, delimiter `;`, `8` columns):
```text
id, nodeA, nodeB, type, length, loadingMax, subnet, voltLvl
```

## 10. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\LineType.csv`

**Header Columns** (`CSV`, delimiter `;`, `6` columns):
```text
id, r, x, b, iMax, type
```

## 11. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\Load.csv`

**Header Columns** (`CSV`, delimiter `;`, `8` columns):
```text
id, node, profile, pLoad, qLoad, sR, subnet, voltLvl
```

## 12. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\LoadProfile.csv`

**Header Columns** (`CSV`, delimiter `;`, `189` columns):
```text
time, BL-H_qload, BL-H_pload, G0-A_qload, G0-A_pload, G0-M_qload, G0-M_pload, G1-A_qload, G1-A_pload, G1-B_qload, G1-B_pload, G1-C_qload, G1-C_pload, G2-A_qload, G2-A_pload, G3-A_qload, G3-A_pload, G3-H_qload, G3-H_pload, G3-M_qload, G3-M_pload, G4-A_qload, G4-A_pload, G4-B_qload, G4-B_pload, G4-M_qload, G4-M_pload, G5-A_qload, G5-A_pload, G6-A_qload, G6-A_pload, H0-A_qload, H0-A_pload, H0-B_qload, H0-B_pload, H0-C_qload, H0-C_pload, H0-G_qload, H0-G_pload, H0-L_qload, H0-L_pload, L0-A_qload, L0-A_pload, L1-A_qload, L1-A_pload, L2-A_qload, L2-A_pload, L2-M_qload, L2-M_pload, WB-H_qload, WB-H_pload, lv_rural1_pload, lv_rural1_qload, lv_rural2_pload, lv_rural2_qload, lv_rural3_pload, lv_rural3_qload, lv_semiurb4_pload, lv_semiurb4_qload, lv_semiurb5_pload, lv_semiurb5_qload, lv_urban6_pload, lv_urban6_qload, mv_comm_qload, mv_comm_pload, mv_rural_qload, mv_rural_pload, mv_semiurb_qload, mv_semiurb_pload, mv_urban_pload, mv_urban_qload, mv_add1_qload, mv_add1_pload, mv_add2_qload, mv_add2_pload, hv_mixed1_pload, hv_mixed2_pload, hv_mixed3_pload, hv_mixed1_qload, hv_mixed2_qload, hv_mixed3_qload, hv_urban_qload, hv_urban_pload, HLS_A_3.7_pload, HLS_A_3.7_qload, HLS_B_3.7_pload, HLS_B_3.7_qload, HLS_C_3.7_pload, HLS_C_3.7_qload, HLS_A_11.0_pload, HLS_A_11.0_qload, HLS_B_11.0_pload, HLS_B_11.0_qload, HLS_A_22.0_pload, HLS_A_22.0_qload, APLS_A_3.7_pload, APLS_A_3.7_qload, APLS_B_3.7_pload, APLS_B_3.7_qload, APLS_A_11.0_pload, APLS_A_11.0_qload, APLS_B_11.0_pload, APLS_B_11.0_qload, APLS_A_22.0_pload, APLS_A_22.0_qload, APLS_A_50.0_pload, APLS_A_50.0_qload, APLS_0.033_pload, APLS_0.033_qload, APLS_0.1014_pload, APLS_0.1014_qload, APLS_0.5202_pload, APLS_0.5202_qload, Air_Alternative_1_pload, Air_Parallel_1_pload, Air_Semi-Parallel_1_pload, Soil_Alternative_1_pload, Air_Alternative_2_pload, Air_Parallel_2_pload, Air_Semi-Parallel_2_pload, Soil_Alternative_2_pload, Air_Alternative_1_qload, Air_Parallel_1_qload, Air_Semi-Parallel_1_qload, Soil_Alternative_1_qload, Air_Alternative_2_qload, Air_Parallel_2_qload, Air_Semi-Parallel_2_qload, Soil_Alternative_2_qload, HS0_pload, HS0_qload, HS1_pload, HS1_qload, HS2_pload, HS2_qload, HS3_pload, HS3_qload, HS4_pload, HS4_qload, HS5_pload, HS5_qload, HS6_pload, HS6_qload, HS7_pload, HS7_qload, HS8_pload, HS8_qload, HS9_pload, HS9_qload, HS10_pload, HS10_qload, HS11_pload, HS11_qload, HS12_pload, HS12_qload, HS13_pload, HS13_qload, HS14_pload, HS14_qload, HS15_pload, HS15_qload, HS16_pload, HS16_qload, HS17_pload, HS17_qload, HS18_pload, HS18_qload, HS19_pload, HS19_qload, HS20_pload, HS20_qload, HS21_pload, HS21_qload, HS22_pload, HS22_qload, HS23_pload, HS23_qload, HS24_pload, HS24_qload, HS25_pload, HS25_qload, HS26_pload, HS26_qload, HS27_pload, HS27_qload, HSexp0_pload, HSexp0_qload, HSexp1_pload, HSexp1_qload
```

## 13. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\Measurement.csv`

**Header Columns** (`CSV`, delimiter `;`, `6` columns):
```text
id, element1, element2, variable, subnet, voltLvl
```

## 14. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\Node.csv`

**Header Columns** (`CSV`, delimiter `;`, `11` columns):
```text
id, type, vmSetp, vaSetp, vmR, vmMin, vmMax, substation, coordID, subnet, voltLvl
```

## 15. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\PowerPlant.csv`

**Header Columns** (`CSV`, delimiter `;`, `15` columns):
```text
id, node, type, profile, calc_type, dspf, pPP, qPP, sR, pMin, pMax, qMin, qMax, subnet, voltLvl
```

## 16. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\PowerPlantProfile.csv`

**Header Columns** (`CSV`, delimiter `;`, `321` columns):
```text
time, imp0, imp1, pp_1, pp_10, pp_100, pp_101, pp_102, pp_103, pp_104, pp_105, pp_106, pp_107, pp_108, pp_109, pp_11, pp_110, pp_111, pp_112, pp_113, pp_114, pp_115, pp_116, pp_117, pp_118, pp_119, pp_12, pp_120, pp_121, pp_122, pp_123, pp_124, pp_125, pp_126, pp_127, pp_128, pp_129, pp_13, pp_130, pp_131, pp_132, pp_133, pp_134, pp_135, pp_136, pp_137, pp_138, pp_139, pp_14, pp_140, pp_141, pp_142, pp_143, pp_144, pp_145, pp_146, pp_147, pp_148, pp_149, pp_15, pp_150, pp_151, pp_152, pp_153, pp_154, pp_155, pp_156, pp_157, pp_158, pp_159, pp_16, pp_160, pp_161, pp_162, pp_163, pp_164, pp_165, pp_166, pp_167, pp_168, pp_169, pp_17, pp_170, pp_171, pp_172, pp_173, pp_174, pp_175, pp_176, pp_177, pp_178, pp_179, pp_18, pp_180, pp_181, pp_182, pp_183, pp_184, pp_185, pp_186, pp_187, pp_188, pp_189, pp_19, pp_190, pp_191, pp_192, pp_193, pp_194, pp_195, pp_196, pp_197, pp_198, pp_199, pp_2, pp_20, pp_200, pp_201, pp_202, pp_203, pp_204, pp_205, pp_206, pp_207, pp_208, pp_209, pp_21, pp_210, pp_211, pp_212, pp_213, pp_214, pp_215, pp_216, pp_217, pp_218, pp_219, pp_22, pp_220, pp_221, pp_222, pp_223, pp_224, pp_225, pp_226, pp_227, pp_228, pp_229, pp_23, pp_230, pp_231, pp_232, pp_233, pp_234, pp_235, pp_236, pp_237, pp_238, pp_239, pp_24, pp_240, pp_241, pp_242, pp_243, pp_244, pp_245, pp_246, pp_247, pp_248, pp_249, pp_25, pp_250, pp_251, pp_252, pp_253, pp_254, pp_255, pp_256, pp_257, pp_258, pp_259, pp_26, pp_260, pp_261, pp_262, pp_263, pp_264, pp_265, pp_266, pp_267, pp_268, pp_269, pp_27, pp_270, pp_271, pp_272, pp_273, pp_274, pp_275, pp_276, pp_277, pp_278, pp_279, pp_28, pp_280, pp_281, pp_282, pp_283, pp_284, pp_285, pp_286, pp_287, pp_288, pp_289, pp_29, pp_290, pp_291, pp_292, pp_293, pp_294, pp_295, pp_296, pp_297, pp_298, pp_299, pp_3, pp_30, pp_300, pp_301, pp_302, pp_303, pp_304, pp_305, pp_306, pp_307, pp_308, pp_309, pp_31, pp_310, pp_311, pp_312, pp_313, pp_314, pp_315, pp_316, pp_317, pp_318, pp_32, pp_33, pp_34, pp_35, pp_36, pp_37, pp_38, pp_39, pp_4, pp_40, pp_41, pp_42, pp_43, pp_44, pp_45, pp_46, pp_47, pp_48, pp_49, pp_5, pp_50, pp_51, pp_52, pp_53, pp_54, pp_55, pp_56, pp_57, pp_58, pp_59, pp_6, pp_60, pp_61, pp_62, pp_63, pp_64, pp_65, pp_66, pp_67, pp_68, pp_69, pp_7, pp_70, pp_71, pp_72, pp_73, pp_74, pp_75, pp_76, pp_77, pp_78, pp_79, pp_8, pp_80, pp_81, pp_82, pp_83, pp_84, pp_85, pp_86, pp_87, pp_88, pp_89, pp_9, pp_90, pp_91, pp_92, pp_93, pp_94, pp_95, pp_96, pp_97, pp_98, pp_99
```

## 17. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\RES.csv`

**Header Columns** (`CSV`, delimiter `;`, `10` columns):
```text
id, node, type, profile, calc_type, pRES, qRES, sR, subnet, voltLvl
```

## 18. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\RESProfile.csv`

**Header Columns** (`CSV`, delimiter `;`, `42` columns):
```text
time, PV1, PV2, PV3, PV4, PV5, PV6, PV7, PV8, WP1, WP2, WP3, WP4, WP5, WP6, WP7, WP8, WP9, WP10, WP11, BM1, BM2, BM3, BM4, BM5, Hydro1, Hydro2, Hydro3, lv_rural1, lv_rural2, lv_rural3, lv_semiurb4, lv_semiurb5, lv_urban6, mv_comm, mv_rural, mv_semiurb, mv_urban, mv_add1, mv_add2, hv_mixed, hv_urban
```

## 19. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\Storage.csv`

**Header Columns** (`CSV`, delimiter `;`, `17` columns):
```text
id, node, type, profile, pStor, qStor, chargeLevel, sR, eStore, etaStore, sdStore, pMin, pMax, qMin, qMax, subnet, voltLvl
```

## 20. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\StorageProfile.csv`

**Header Columns** (`CSV`, delimiter `;`, `61` columns):
```text
time, Storage_PV8_L1-A, Storage_PV5_L2-A, Storage_PV5_L1-A, Storage_PV8_L2-A, Storage_PV3_H0-A, Storage_PV7_H0-G, Storage_PV4_H0-A, Storage_PV3_G1-B, Storage_PV7_H0-C, Storage_PV1_H0-B, Storage_PV3_G6-A, Storage_PV3_H0-G, Storage_PV4_H0-G, Storage_PV3_H0-B, Storage_PV4_H0-L, Storage_PV1_H0-C, Storage_PV7_H0-B, Storage_PV7_H0-L, Storage_PV4_H0-C, Storage_PV5_H0-A, Storage_PV5_G2-A, Storage_PV5_H0-G, Storage_PV5_G4-A, Storage_PV6_H0-C, Storage_PV5_H0-L, Storage_PV5_G4-B, Storage_PV8_H0-B, Storage_PV2_H0-G, Storage_PV2_H0-B, Storage_PV5_H0-B, Storage_PV8_G5-A, Storage_PV5_G1-C, Storage_PV2_H0-A, Storage_PV2_G3-A, Storage_PV8_H0-L, Storage_PV6_H0-B, Storage_PV8_H0-C, Storage_PV4_G4-M, Storage_PV1_G3-M, Storage_PV4_G2-A, Storage_PV4_3%_e_MWh, Storage_PV6_3%_e_MWh, Storage_WP10_3%_e_MWh, Storage_WP4_3%_e_MWh, Storage_WP7_3%_e_MWh, Storage_WP11_3%_e_MWh, Storage_WP5_3%_e_MWh, Storage_WP2_3%_e_MWh, lv_rural1, lv_rural2, lv_rural3, lv_semiurb4, lv_semiurb5, lv_urban6, mv_comm, mv_rural, mv_semiurb, mv_urban, hv_mixed, hv_urban
```

## 21. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\StudyCases.csv`

**Header Columns** (`CSV`, delimiter `;`, `7` columns):
```text
Study Case, pload, qload, Wind_p, PV_p, RES_p, Slack_vm
```

## 22. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\Substation.csv`

**Header Columns** (`CSV`, delimiter `;`, `3` columns):
```text
id, subnet, voltLvl
```

## 23. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\Switch.csv`

**Header Columns** (`CSV`, delimiter `;`, `8` columns):
```text
id, nodeA, nodeB, type, cond, substation, subnet, voltLvl
```

## 24. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\Transformer.csv`

**Header Columns** (`CSV`, delimiter `;`, `11` columns):
```text
id, nodeHV, nodeLV, type, tappos, autoTap, autoTapSide, loadingMax, substation, subnet, voltLvl
```

## 25. (CSV) — 1 file(s)

**Locations:**
- `data\raw\grid_network\simbench\TransformerType.csv`

**Header Columns** (`CSV`, delimiter `;`, `16` columns):
```text
id, sR, vmHV, vmLV, va0, vmImp, pCu, pFe, iNoLoad, tapable, tapside, dVm, dVa, tapNeutr, tapMin, tapMax
```

## 26. (CSV) — 250 file(s)

**Locations:**
- `data\raw\india\battery_reference\02.February\` (14 files): `20190213.csv`, `20190214.csv`, `20190215.csv`, `20190216.csv`, `20190218.csv`, `20190220.csv`, `20190221.csv`, `20190222.csv`, `20190223.csv`, `20190224.csv`, `20190225.csv`, `20190226.csv`, `20190227.csv`, `20190228.csv`
- `data\raw\india\battery_reference\03.March\` (28 files): `20190301.csv`, `20190302.csv`, `20190304.csv`, `20190305.csv`, `20190306.csv`, `20190307.csv`, `20190308.csv`, `20190309.csv`, `20190311.csv`, `20190312.csv`, `20190314.csv`, `20190315.csv`, `20190316.csv`, `20190317.csv`, `20190318.csv`, `20190319.csv`, `20190320.csv`, `20190321.csv`, `20190322.csv`, `20190323.csv`, `20190324.csv`, `20190325.csv`, `20190326.csv`, `20190327.csv`, `20190328.csv`, `20190329.csv`, `20190330.csv`, `20190331.csv`
- `data\raw\india\battery_reference\04.April\` (21 files): `20190401.csv`, `20190402.csv`, `20190403.csv`, `20190404.csv`, `20190405.csv`, `20190406.csv`, `20190407.csv`, `20190408.csv`, `20190410.csv`, `20190411.csv`, `20190412.csv`, `20190413.csv`, `20190414.csv`, `20190416.csv`, `20190417.csv`, `20190418.csv`, `20190419.csv`, `20190420.csv`, `20190421.csv`, `20190422.csv`, `20190423.csv`
- `data\raw\india\battery_reference\05.May\` (19 files): `20190502.csv`, `20190503.csv`, `20190506.csv`, `20190507.csv`, `20190508.csv`, `20190509.csv`, `20190510.csv`, `20190511.csv`, `20190512.csv`, `20190513.csv`, `20190514.csv`, `20190524.csv`, `20190525.csv`, `20190526.csv`, `20190527.csv`, `20190528.csv`, `20190529.csv`, `20190530.csv`, `20190531.csv`
- `data\raw\india\battery_reference\06.June\` (27 files): `20190601.csv`, `20190602.csv`, `20190604.csv`, `20190605.csv`, `20190606.csv`, `20190607.csv`, `20190608.csv`, `20190610.csv`, `20190611.csv`, `20190612.csv`, `20190613.csv`, `20190614.csv`, `20190615.csv`, `20190616.csv`, `20190617.csv`, `20190618.csv`, `20190619.csv`, `20190620.csv`, `20190621.csv`, `20190622.csv`, `20190623.csv`, `20190624.csv`, `20190625.csv`, `20190626.csv`, `20190627.csv`, `20190628.csv`, `20190629.csv`
- `data\raw\india\battery_reference\07.July\` (24 files): `20190701.csv`, `20190702.csv`, `20190703.csv`, `20190704.csv`, `20190705.csv`, `20190708.csv`, `20190709.csv`, `20190710.csv`, `20190711.csv`, `20190712.csv`, `20190713.csv`, `20190715.csv`, `20190716.csv`, `20190717.csv`, `20190718.csv`, `20190719.csv`, `20190722.csv`, `20190723.csv`, `20190724.csv`, `20190725.csv`, `20190726.csv`, `20190729.csv`, `20190730.csv`, `20190731.csv`
- `data\raw\india\battery_reference\08.August\` (27 files): `20190801.csv`, `20190802.csv`, `20190803.csv`, `20190804.csv`, `20190805.csv`, `20190806.csv`, `20190808.csv`, `20190809.csv`, `20190810.csv`, `20190812.csv`, `20190813.csv`, `20190814.csv`, `20190815.csv`, `20190816.csv`, `20190817.csv`, `20190820.csv`, `20190821.csv`, `20190822.csv`, `20190823.csv`, `20190824.csv`, `20190825.csv`, `20190826.csv`, `20190827.csv`, `20190828.csv`, `20190829.csv`, `20190830.csv`, `20190831.csv`
- `data\raw\india\battery_reference\09.September\` (26 files): `20190902.csv`, `20190903.csv`, `20190904.csv`, `20190905.csv`, `20190906.csv`, `20190907.csv`, `20190909.csv`, `20190910.csv`, `20190911.csv`, `20190912.csv`, `20190913.csv`, `20190914.csv`, `20190916.csv`, `20190917.csv`, `20190918.csv`, `20190919.csv`, `20190920.csv`, `20190921.csv`, `20190922.csv`, `20190923.csv`, `20190924.csv`, `20190925.csv`, `20190926.csv`, `20190927.csv`, `20190928.csv`, `20190930.csv`
- `data\raw\india\battery_reference\10.October\` (26 files): `20191001.csv`, `20191002.csv`, `20191003.csv`, `20191004.csv`, `20191005.csv`, `20191007.csv`, `20191008.csv`, `20191009.csv`, `20191010.csv`, `20191011.csv`, `20191012.csv`, `20191015.csv`, `20191016.csv`, `20191017.csv`, `20191018.csv`, `20191019.csv`, `20191021.csv`, `20191022.csv`, `20191023.csv`, `20191024.csv`, `20191025.csv`, `20191026.csv`, `20191028.csv`, `20191029.csv`, `20191030.csv`, `20191031.csv`
- `data\raw\india\battery_reference\11.November\` (23 files): `20191101.csv`, `20191102.csv`, `20191105.csv`, `20191106.csv`, `20191107.csv`, `20191108.csv`, `20191109.csv`, `20191112.csv`, `20191113.csv`, `20191114.csv`, `20191115.csv`, `20191116.csv`, `20191118.csv`, `20191119.csv`, `20191120.csv`, `20191121.csv`, `20191122.csv`, `20191123.csv`, `20191125.csv`, `20191126.csv`, `20191127.csv`, `20191128.csv`, `20191129.csv`
- `data\raw\india\battery_reference\12.December\` (15 files): `20191202.csv`, `20191203.csv`, `20191204.csv`, `20191205.csv`, `20191206.csv`, `20191209.csv`, `20191210.csv`, `20191211.csv`, `20191212.csv`, `20191213.csv`, `20191218.csv`, `20191219.csv`, `20191220.csv`, `20191221.csv`, `20191222.csv`

**Header Columns** (`CSV`, delimiter `,`, `15` columns):
```text
TIME, P_PV, LOAD, P_BAT, P_GRID, P_BAT_kWh, DELTA_ESS, SOC_REAL, ESS_MAX, ESS_INI, Unnamed: 10, BDR (Kwh), BDR_Min, BDR_Max, DOD(%)
```

## 27. (CSV) — 4 file(s)

**Locations:**
- `data\raw\india\battery_reference\02.February\20190217.csv`
- `data\raw\india\battery_reference\02.February\20190219.csv`
- `data\raw\india\battery_reference\03.March\20190310.csv`
- `data\raw\india\battery_reference\04.April\20190409.csv`

**Header Columns** (`CSV`, delimiter `,`, `15` columns):
```text
TIME, P_PV, LOAD, P_BAT, P_GRID, P_BAT_kWh, DELTA_ESS, SOC_REAL, ESS_MAX, ESS_INI, Unnamed: 9, BDR (Kwh), BDR_Min, BDR_Max, DOD(%)
```

## 28. (CSV) — 1 file(s)

**Locations:**
- `data\raw\india\battery_reference\03.March\20190313.csv`

**Header Columns** (`CSV`, delimiter `,`, `15` columns):
```text
9, P_PV, LOAD, P_BAT, P_GRID, P_BAT_kWh, DELTA_ESS, SOC_REAL, ESS_MAX, ESS_INI, Unnamed: 10, BDR (Kwh), BDR_Min, BDR_Max, DOD(%)
```

## 29. (CSV) — 1 file(s)

**Locations:**
- `data\raw\india\diesel_reference\CHETNA_Power_Plants_daily.csv`

**Header Columns** (`CSV`, delimiter `,`, `15` columns):
```text
state, date, plant_name, unit, type, fiscal_year, actual_GWh, net_generation, outage_flag, emissions_tons, prediction_flag, emissions_tons_lower_95, emissions_tons_upper_95, emissions_tons_knn_q05, emissions_tons_knn_q95
```

## 30. (CSV) — 1 file(s)

**Locations:**
- `data\raw\india\diesel_reference\CHETNA_Power_Plants_inventory.csv`

**Header Columns** (`CSV`, delimiter `,`, `40` columns):
```text
zone_name, type, state_id, fiscal_year, plant_name, unit, possible_names, latitude, longitude, unit_status, start_year, retired_year, fuel_gem, technology, fuel1, fuel2, installed_capacity_mw, monitored_capacity_mw, net_generation_mu, fuel_1_consumption_if_coal_only_national_coal, fuel_1_consumption_only_for_imported_coal, fuel_2_consumption, gcvkcal_kg_fuel_1_if_coal_only_national_coal, gcvkcal_kg_fuel_1_only_for_imported_coal, gcvkcal_kg_fuel_2, co2ton_fuel_1, co2ton_fuel_2, co2_fuel2_pct, total_co2ton, emission_factor_ton_mwh, auxilary_cons_pct_cal, is_emission_factor_predicted, daily_agg_gross_GWh, lower_95_prediction_emission_factor_ton_mwh, upper_95_prediction_emission_factor_ton_mwh, emission_factor_ton_mwh_knn_q05, emission_factor_ton_mwh_knn_q25, emission_factor_ton_mwh_knn_q75, emission_factor_ton_mwh_knn_q95, emission_factor_ton_mwh_knn_mean
```

## 31. (XLS) — 1 file(s)

**Locations:**
- `data\raw\india\generation\regional-generation.xls`

**Header Columns — Sheet `OPM1_2`** (`11` columns):
```text
C1-C7 (merged): POWER STATION, C8: MONITORED CAP. (MW), C9: GENERATION (MU) | TODAY'S PROGRAM, C10: GENERATION (MU) | TODAY'S ACTUAL, C11: GENERATION (MU) | APRIL 1 TILL DATE (2026-27) | PROG., C12: GENERATION (MU) | APRIL 1 TILL DATE (2026-27) | ACTUAL, C13: COAL STOCK IN DAYS | 23-11-2026, C14: CAP. UNDER OUTAGE (MW), C15-C16 (merged): OUTAGE DATE (DD/MM/YYYY HH24:MI), C17: EXPECTED DATE / SYNC. DATE, C18: REMARKS
```

## 32. (CSV) — 1 file(s)

**Locations:**
- `data\raw\india\weather\telangana.csv`

**Header Columns** (`CSV`, delimiter `,`, `22` columns):
```text
date, 10m_u_component_of_wind_min, 10m_u_component_of_wind_mean, 10m_u_component_of_wind_max, 10m_v_component_of_wind_min, 10m_v_component_of_wind_mean, 10m_v_component_of_wind_max, 2m_temperature_min, 2m_temperature_mean, 2m_temperature_max, 2m_dewpoint_temperature_min, 2m_dewpoint_temperature_mean, 2m_dewpoint_temperature_max, surface_solar_radiation_downwards_min, surface_solar_radiation_downwards_mean, surface_solar_radiation_downwards_max, total_cloud_cover_min, total_cloud_cover_mean, total_cloud_cover_max, utci_min, utci_mean, utci_max
```

## 33. (CSV) — 1 file(s)

**Locations:**
- `data\raw\india\weather\humidity\Humidity.csv`

**Header Columns** (`NASA/POWER CSV`, delimiter `,`, `5` columns):
```text
YEAR, MO, DY, HR, QV2M
```

## 34. (CSV) — 1 file(s)

**Locations:**
- `data\raw\india\weather\solar\Solar_radiation.csv`

**Header Columns** (`NASA/POWER CSV`, delimiter `,`, `5` columns):
```text
YEAR, MO, DY, HR, ALLSKY_SFC_SW_DWN
```

## 35. (CSV) — 1 file(s)

**Locations:**
- `data\raw\india\weather\solar\pv_specs\CEC Inverters.csv`

**Header Columns** (`CEC/SAM Spec CSV (3-row header)`, delimiter `,`, `17` columns):
```text
Name, Vac, Pso, Paco, Pdco, Vdco, C0, C1, C2, C3, Pnt, Vdcmax, Idcmax, Mppt_low, Mppt_high, CEC_Date, CEC_hybrid
```
**Units Row:**
```text
Units, V, W, W, W, V, 1/W, 1/V, 1/V, 1/V, W, V, A, V, V, , 
```
**SAM Keys Row:**
```text
[0], inv_snl_ac_voltage, inv_snl_pso, inv_snl_paco, inv_snl_pdco, inv_snl_vdco, inv_snl_c0, inv_snl_c1, inv_snl_c2, inv_snl_c3, inv_snl_pnt, inv_snl_vdcmax, inv_snl_idcmax, inv_snl_mppt_low, inv_snl_mppt_hi, inv_cec_date, inv_cec_hybrid
```

## 36. (CSV) — 1 file(s)

**Locations:**
- `data\raw\india\weather\solar\pv_specs\CEC Modules.csv`

**Header Columns** (`CEC/SAM Spec CSV (3-row header)`, delimiter `,`, `27` columns):
```text
Name, Manufacturer, Technology, Bifacial, STC, PTC, A_c, Length, Width, N_s, I_sc_ref, V_oc_ref, I_mp_ref, V_mp_ref, alpha_sc, beta_oc, T_NOCT, a_ref, I_L_ref, I_o_ref, R_s, R_sh_ref, Adjust, gamma_pmp, BIPV, Version, Date
```
**Units Row:**
```text
Units, , , , , , m2, m, m, , A, V, A, V, A/K, V/K, C, V, A, A, Ohm, Ohm, %, %/K, , , 
```
**SAM Keys Row:**
```text
[0], lib_manufacturer, cec_material, lib_is_bifacial, , , cec_area, lib_length, lib_width, cec_n_s, cec_i_sc_ref, cec_v_oc_ref, cec_i_mp_ref, cec_v_mp_ref, cec_alpha_sc, cec_beta_oc, cec_t_noct, cec_a_ref, cec_i_l_ref, cec_i_o_ref, cec_r_s, cec_r_sh_ref, cec_adjust, cec_gamma_pmp, , , 
```

## 37. (CSV) — 1 file(s)

**Locations:**
- `data\raw\india\weather\temperature\Temperature.csv`

**Header Columns** (`NASA/POWER CSV`, delimiter `,`, `5` columns):
```text
YEAR, MO, DY, HR, T2M
```

## 38. (CSV) — 1 file(s)

**Locations:**
- `data\raw\india\weather\wind\wind.csv`

**Header Columns** (`NASA/POWER CSV`, delimiter `,`, `5` columns):
```text
YEAR, MO, DY, HR, WS10M
```

## 39. (CSV) — 1 file(s)

**Locations:**
- `data\raw\india\weather\wind\turbine_specs\IEA_Reference_3.4MW_130.csv`

**Header Columns** (`CSV`, delimiter `,`, `5` columns):
```text
Wind Speed [m/s], Power [kW], Cp [-], Thrust [kN], Ct [-]
```

## 40. (CSV) — 1 file(s)

**Locations:**
- `data\reference\equipment_specs\diesel\CAT_C7.1_fuel_curve.csv`

**Header Columns** (`CSV`, delimiter `,`, `4` columns):
```text
generator_model, rated_power_kW, load_percent, fuel_L_per_hour
```

## 41. (PDF) — 1 file(s)

**Locations:**
- `data\reference\equipment_specs\diesel\LEHE1245-05.pdf`

**PDF Spec Tables** (Cat 3512B Diesel Generator Sets (9 pages, PDF spec sheet)):
- **Engine Specifications**: `Bore – mm (in), Stroke – mm (in), Displacement – L (in³), Compression Ratio, Aspiration, Fuel System, Governor Type`
- **Power Ratings Table**: `Standby 50 Hz kVA (ekW), Mission Critical 50 Hz kVA (ekW), Prime 50 Hz kVA (ekW), Emissions Performance`
- **Package Performance Tables (30°C / 60°C / 90°C SCAC; Low Fuel & Low Emissions)**: `Performance, Standby, Mission Critical, Prime, Fuel Consumption (100%, 75%, 50%, 25% load with fan – L/hr), Cooling System, Inlet Air, Exhaust System, Heat Rejection, Emissions* (Nominal: NOx, CO, HC, PM), Emissions* (Potential Site Variation: NOx, CO, HC, PM)`
- **Weights and Dimensions**: `Dim "A" mm (in), Dim "B" mm (in), Dim "C" mm (in), Dry Weight kg (lb)`

## 42. (PDF) — 1 file(s)

**Locations:**
- `data\reference\equipment_specs\diesel\LEHE1585-03.pdf`

**PDF Spec Tables** (Cat C7.1 Diesel Generator Sets (3 pages, PDF spec sheet)):
- **Engine Specifications**: `Engine Model, Bore x Stroke, Displacement, Compression Ratio, Aspiration, Fuel Injection System, Governor`
- **Power Ratings Table**: `Model, Standby (250 kVA, 200 ekW), Emission Strategy (US EPA TIER III)`
- **Package Performance Table (Standby: 60Hz)**: `Performance, Standby, Fuel Consumption (100%, 75%, 50%, 25% load with fan – L/hr), Cooling System, Inlet Air, Exhaust System, Heat Rejection`
- **Emissions (Nominal)**: `Standby, NOx + HC mg/Nm³ (g/hp-hr), CO mg/Nm³ (g/hp-hr), PM mg/Nm³ (g/hp-hr)`
- **Alternator**: `Duty Cycle, Phase, Voltages*, V, Current Amps, Excitation, Frame (LC5014F, LC5014H, LC5014J, LC5024F, LC5024H), Temperature Rise @ 40°C, Motor Starting Capability @ 30% Voltage Dip skVA`
- **Weights & Dimensions**: `Dim "A" mm (in), Dim "B" mm (in), Dim "C" mm (in), Dry Weight kg (lb)`
