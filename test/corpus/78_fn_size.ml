(* A function far past sci's 2000-line warning in one piece: a long
   sequence, a two-hundred-case match, and a deep arithmetic chain.
   The frontend must split all three, and the tail loop must stay
   constant-stack through the split. *)
let big x =
  let a = ref x in
  a := !a + 0 * 3 - 0; a := !a lxor (0 lsl 2);
  a := !a + 1 * 3 - 1; a := !a lxor (1 lsl 2);
  a := !a + 2 * 3 - 2; a := !a lxor (2 lsl 2);
  a := !a + 3 * 3 - 3; a := !a lxor (3 lsl 2);
  a := !a + 4 * 3 - 4; a := !a lxor (4 lsl 2);
  a := !a + 5 * 3 - 5; a := !a lxor (5 lsl 2);
  a := !a + 6 * 3 - 6; a := !a lxor (6 lsl 2);
  a := !a + 7 * 3 - 0; a := !a lxor (7 lsl 2);
  a := !a + 8 * 3 - 1; a := !a lxor (8 lsl 2);
  a := !a + 9 * 3 - 2; a := !a lxor (9 lsl 2);
  a := !a + 10 * 3 - 3; a := !a lxor (10 lsl 2);
  a := !a + 11 * 3 - 4; a := !a lxor (11 lsl 2);
  a := !a + 12 * 3 - 5; a := !a lxor (12 lsl 2);
  a := !a + 13 * 3 - 6; a := !a lxor (13 lsl 2);
  a := !a + 14 * 3 - 0; a := !a lxor (14 lsl 2);
  a := !a + 15 * 3 - 1; a := !a lxor (15 lsl 2);
  a := !a + 16 * 3 - 2; a := !a lxor (16 lsl 2);
  a := !a + 17 * 3 - 3; a := !a lxor (17 lsl 2);
  a := !a + 18 * 3 - 4; a := !a lxor (18 lsl 2);
  a := !a + 19 * 3 - 5; a := !a lxor (19 lsl 2);
  a := !a + 20 * 3 - 6; a := !a lxor (20 lsl 2);
  a := !a + 21 * 3 - 0; a := !a lxor (21 lsl 2);
  a := !a + 22 * 3 - 1; a := !a lxor (22 lsl 2);
  a := !a + 23 * 3 - 2; a := !a lxor (23 lsl 2);
  a := !a + 24 * 3 - 3; a := !a lxor (24 lsl 2);
  a := !a + 25 * 3 - 4; a := !a lxor (25 lsl 2);
  a := !a + 26 * 3 - 5; a := !a lxor (26 lsl 2);
  a := !a + 27 * 3 - 6; a := !a lxor (27 lsl 2);
  a := !a + 28 * 3 - 0; a := !a lxor (28 lsl 2);
  a := !a + 29 * 3 - 1; a := !a lxor (29 lsl 2);
  a := !a + 30 * 3 - 2; a := !a lxor (30 lsl 2);
  a := !a + 31 * 3 - 3; a := !a lxor (31 lsl 2);
  a := !a + 32 * 3 - 4; a := !a lxor (32 lsl 2);
  a := !a + 33 * 3 - 5; a := !a lxor (33 lsl 2);
  a := !a + 34 * 3 - 6; a := !a lxor (34 lsl 2);
  a := !a + 35 * 3 - 0; a := !a lxor (35 lsl 2);
  a := !a + 36 * 3 - 1; a := !a lxor (36 lsl 2);
  a := !a + 37 * 3 - 2; a := !a lxor (37 lsl 2);
  a := !a + 38 * 3 - 3; a := !a lxor (38 lsl 2);
  a := !a + 39 * 3 - 4; a := !a lxor (39 lsl 2);
  a := !a + 40 * 3 - 5; a := !a lxor (40 lsl 2);
  a := !a + 41 * 3 - 6; a := !a lxor (41 lsl 2);
  a := !a + 42 * 3 - 0; a := !a lxor (42 lsl 2);
  a := !a + 43 * 3 - 1; a := !a lxor (43 lsl 2);
  a := !a + 44 * 3 - 2; a := !a lxor (44 lsl 2);
  a := !a + 45 * 3 - 3; a := !a lxor (45 lsl 2);
  a := !a + 46 * 3 - 4; a := !a lxor (46 lsl 2);
  a := !a + 47 * 3 - 5; a := !a lxor (47 lsl 2);
  a := !a + 48 * 3 - 6; a := !a lxor (48 lsl 2);
  a := !a + 49 * 3 - 0; a := !a lxor (49 lsl 2);
  a := !a + 50 * 3 - 1; a := !a lxor (50 lsl 2);
  a := !a + 51 * 3 - 2; a := !a lxor (51 lsl 2);
  a := !a + 52 * 3 - 3; a := !a lxor (52 lsl 2);
  a := !a + 53 * 3 - 4; a := !a lxor (53 lsl 2);
  a := !a + 54 * 3 - 5; a := !a lxor (54 lsl 2);
  a := !a + 55 * 3 - 6; a := !a lxor (55 lsl 2);
  a := !a + 56 * 3 - 0; a := !a lxor (56 lsl 2);
  a := !a + 57 * 3 - 1; a := !a lxor (57 lsl 2);
  a := !a + 58 * 3 - 2; a := !a lxor (58 lsl 2);
  a := !a + 59 * 3 - 3; a := !a lxor (59 lsl 2);
  a := !a + 60 * 3 - 4; a := !a lxor (60 lsl 2);
  a := !a + 61 * 3 - 5; a := !a lxor (61 lsl 2);
  a := !a + 62 * 3 - 6; a := !a lxor (62 lsl 2);
  a := !a + 63 * 3 - 0; a := !a lxor (63 lsl 2);
  a := !a + 64 * 3 - 1; a := !a lxor (64 lsl 2);
  a := !a + 65 * 3 - 2; a := !a lxor (65 lsl 2);
  a := !a + 66 * 3 - 3; a := !a lxor (66 lsl 2);
  a := !a + 67 * 3 - 4; a := !a lxor (67 lsl 2);
  a := !a + 68 * 3 - 5; a := !a lxor (68 lsl 2);
  a := !a + 69 * 3 - 6; a := !a lxor (69 lsl 2);
  a := !a + 70 * 3 - 0; a := !a lxor (70 lsl 2);
  a := !a + 71 * 3 - 1; a := !a lxor (71 lsl 2);
  a := !a + 72 * 3 - 2; a := !a lxor (72 lsl 2);
  a := !a + 73 * 3 - 3; a := !a lxor (73 lsl 2);
  a := !a + 74 * 3 - 4; a := !a lxor (74 lsl 2);
  a := !a + 75 * 3 - 5; a := !a lxor (75 lsl 2);
  a := !a + 76 * 3 - 6; a := !a lxor (76 lsl 2);
  a := !a + 77 * 3 - 0; a := !a lxor (77 lsl 2);
  a := !a + 78 * 3 - 1; a := !a lxor (78 lsl 2);
  a := !a + 79 * 3 - 2; a := !a lxor (79 lsl 2);
  a := !a + 80 * 3 - 3; a := !a lxor (80 lsl 2);
  a := !a + 81 * 3 - 4; a := !a lxor (81 lsl 2);
  a := !a + 82 * 3 - 5; a := !a lxor (82 lsl 2);
  a := !a + 83 * 3 - 6; a := !a lxor (83 lsl 2);
  a := !a + 84 * 3 - 0; a := !a lxor (84 lsl 2);
  a := !a + 85 * 3 - 1; a := !a lxor (85 lsl 2);
  a := !a + 86 * 3 - 2; a := !a lxor (86 lsl 2);
  a := !a + 87 * 3 - 3; a := !a lxor (87 lsl 2);
  a := !a + 88 * 3 - 4; a := !a lxor (88 lsl 2);
  a := !a + 89 * 3 - 5; a := !a lxor (89 lsl 2);
  a := !a + 90 * 3 - 6; a := !a lxor (90 lsl 2);
  a := !a + 91 * 3 - 0; a := !a lxor (91 lsl 2);
  a := !a + 92 * 3 - 1; a := !a lxor (92 lsl 2);
  a := !a + 93 * 3 - 2; a := !a lxor (93 lsl 2);
  a := !a + 94 * 3 - 3; a := !a lxor (94 lsl 2);
  a := !a + 95 * 3 - 4; a := !a lxor (95 lsl 2);
  a := !a + 96 * 3 - 5; a := !a lxor (96 lsl 2);
  a := !a + 97 * 3 - 6; a := !a lxor (97 lsl 2);
  a := !a + 98 * 3 - 0; a := !a lxor (98 lsl 2);
  a := !a + 99 * 3 - 1; a := !a lxor (99 lsl 2);
  a := !a + 100 * 3 - 2; a := !a lxor (100 lsl 2);
  a := !a + 101 * 3 - 3; a := !a lxor (101 lsl 2);
  a := !a + 102 * 3 - 4; a := !a lxor (102 lsl 2);
  a := !a + 103 * 3 - 5; a := !a lxor (103 lsl 2);
  a := !a + 104 * 3 - 6; a := !a lxor (104 lsl 2);
  a := !a + 105 * 3 - 0; a := !a lxor (105 lsl 2);
  a := !a + 106 * 3 - 1; a := !a lxor (106 lsl 2);
  a := !a + 107 * 3 - 2; a := !a lxor (107 lsl 2);
  a := !a + 108 * 3 - 3; a := !a lxor (108 lsl 2);
  a := !a + 109 * 3 - 4; a := !a lxor (109 lsl 2);
  a := !a + 110 * 3 - 5; a := !a lxor (110 lsl 2);
  a := !a + 111 * 3 - 6; a := !a lxor (111 lsl 2);
  a := !a + 112 * 3 - 0; a := !a lxor (112 lsl 2);
  a := !a + 113 * 3 - 1; a := !a lxor (113 lsl 2);
  a := !a + 114 * 3 - 2; a := !a lxor (114 lsl 2);
  a := !a + 115 * 3 - 3; a := !a lxor (115 lsl 2);
  a := !a + 116 * 3 - 4; a := !a lxor (116 lsl 2);
  a := !a + 117 * 3 - 5; a := !a lxor (117 lsl 2);
  a := !a + 118 * 3 - 6; a := !a lxor (118 lsl 2);
  a := !a + 119 * 3 - 0; a := !a lxor (119 lsl 2);
  a := !a + 120 * 3 - 1; a := !a lxor (120 lsl 2);
  a := !a + 121 * 3 - 2; a := !a lxor (121 lsl 2);
  a := !a + 122 * 3 - 3; a := !a lxor (122 lsl 2);
  a := !a + 123 * 3 - 4; a := !a lxor (123 lsl 2);
  a := !a + 124 * 3 - 5; a := !a lxor (124 lsl 2);
  a := !a + 125 * 3 - 6; a := !a lxor (125 lsl 2);
  a := !a + 126 * 3 - 0; a := !a lxor (126 lsl 2);
  a := !a + 127 * 3 - 1; a := !a lxor (127 lsl 2);
  a := !a + 128 * 3 - 2; a := !a lxor (128 lsl 2);
  a := !a + 129 * 3 - 3; a := !a lxor (129 lsl 2);
  a := !a + 130 * 3 - 4; a := !a lxor (130 lsl 2);
  a := !a + 131 * 3 - 5; a := !a lxor (131 lsl 2);
  a := !a + 132 * 3 - 6; a := !a lxor (132 lsl 2);
  a := !a + 133 * 3 - 0; a := !a lxor (133 lsl 2);
  a := !a + 134 * 3 - 1; a := !a lxor (134 lsl 2);
  a := !a + 135 * 3 - 2; a := !a lxor (135 lsl 2);
  a := !a + 136 * 3 - 3; a := !a lxor (136 lsl 2);
  a := !a + 137 * 3 - 4; a := !a lxor (137 lsl 2);
  a := !a + 138 * 3 - 5; a := !a lxor (138 lsl 2);
  a := !a + 139 * 3 - 6; a := !a lxor (139 lsl 2);
  a := !a + 140 * 3 - 0; a := !a lxor (140 lsl 2);
  a := !a + 141 * 3 - 1; a := !a lxor (141 lsl 2);
  a := !a + 142 * 3 - 2; a := !a lxor (142 lsl 2);
  a := !a + 143 * 3 - 3; a := !a lxor (143 lsl 2);
  a := !a + 144 * 3 - 4; a := !a lxor (144 lsl 2);
  a := !a + 145 * 3 - 5; a := !a lxor (145 lsl 2);
  a := !a + 146 * 3 - 6; a := !a lxor (146 lsl 2);
  a := !a + 147 * 3 - 0; a := !a lxor (147 lsl 2);
  a := !a + 148 * 3 - 1; a := !a lxor (148 lsl 2);
  a := !a + 149 * 3 - 2; a := !a lxor (149 lsl 2);
  a := !a + 150 * 3 - 3; a := !a lxor (150 lsl 2);
  a := !a + 151 * 3 - 4; a := !a lxor (151 lsl 2);
  a := !a + 152 * 3 - 5; a := !a lxor (152 lsl 2);
  a := !a + 153 * 3 - 6; a := !a lxor (153 lsl 2);
  a := !a + 154 * 3 - 0; a := !a lxor (154 lsl 2);
  a := !a + 155 * 3 - 1; a := !a lxor (155 lsl 2);
  a := !a + 156 * 3 - 2; a := !a lxor (156 lsl 2);
  a := !a + 157 * 3 - 3; a := !a lxor (157 lsl 2);
  a := !a + 158 * 3 - 4; a := !a lxor (158 lsl 2);
  a := !a + 159 * 3 - 5; a := !a lxor (159 lsl 2);
  a := !a + 160 * 3 - 6; a := !a lxor (160 lsl 2);
  a := !a + 161 * 3 - 0; a := !a lxor (161 lsl 2);
  a := !a + 162 * 3 - 1; a := !a lxor (162 lsl 2);
  a := !a + 163 * 3 - 2; a := !a lxor (163 lsl 2);
  a := !a + 164 * 3 - 3; a := !a lxor (164 lsl 2);
  a := !a + 165 * 3 - 4; a := !a lxor (165 lsl 2);
  a := !a + 166 * 3 - 5; a := !a lxor (166 lsl 2);
  a := !a + 167 * 3 - 6; a := !a lxor (167 lsl 2);
  a := !a + 168 * 3 - 0; a := !a lxor (168 lsl 2);
  a := !a + 169 * 3 - 1; a := !a lxor (169 lsl 2);
  a := !a + 170 * 3 - 2; a := !a lxor (170 lsl 2);
  a := !a + 171 * 3 - 3; a := !a lxor (171 lsl 2);
  a := !a + 172 * 3 - 4; a := !a lxor (172 lsl 2);
  a := !a + 173 * 3 - 5; a := !a lxor (173 lsl 2);
  a := !a + 174 * 3 - 6; a := !a lxor (174 lsl 2);
  a := !a + 175 * 3 - 0; a := !a lxor (175 lsl 2);
  a := !a + 176 * 3 - 1; a := !a lxor (176 lsl 2);
  a := !a + 177 * 3 - 2; a := !a lxor (177 lsl 2);
  a := !a + 178 * 3 - 3; a := !a lxor (178 lsl 2);
  a := !a + 179 * 3 - 4; a := !a lxor (179 lsl 2);
  a := !a + 180 * 3 - 5; a := !a lxor (180 lsl 2);
  a := !a + 181 * 3 - 6; a := !a lxor (181 lsl 2);
  a := !a + 182 * 3 - 0; a := !a lxor (182 lsl 2);
  a := !a + 183 * 3 - 1; a := !a lxor (183 lsl 2);
  a := !a + 184 * 3 - 2; a := !a lxor (184 lsl 2);
  a := !a + 185 * 3 - 3; a := !a lxor (185 lsl 2);
  a := !a + 186 * 3 - 4; a := !a lxor (186 lsl 2);
  a := !a + 187 * 3 - 5; a := !a lxor (187 lsl 2);
  a := !a + 188 * 3 - 6; a := !a lxor (188 lsl 2);
  a := !a + 189 * 3 - 0; a := !a lxor (189 lsl 2);
  a := !a + 190 * 3 - 1; a := !a lxor (190 lsl 2);
  a := !a + 191 * 3 - 2; a := !a lxor (191 lsl 2);
  a := !a + 192 * 3 - 3; a := !a lxor (192 lsl 2);
  a := !a + 193 * 3 - 4; a := !a lxor (193 lsl 2);
  a := !a + 194 * 3 - 5; a := !a lxor (194 lsl 2);
  a := !a + 195 * 3 - 6; a := !a lxor (195 lsl 2);
  a := !a + 196 * 3 - 0; a := !a lxor (196 lsl 2);
  a := !a + 197 * 3 - 1; a := !a lxor (197 lsl 2);
  a := !a + 198 * 3 - 2; a := !a lxor (198 lsl 2);
  a := !a + 199 * 3 - 3; a := !a lxor (199 lsl 2);
  a := !a + 200 * 3 - 4; a := !a lxor (200 lsl 2);
  a := !a + 201 * 3 - 5; a := !a lxor (201 lsl 2);
  a := !a + 202 * 3 - 6; a := !a lxor (202 lsl 2);
  a := !a + 203 * 3 - 0; a := !a lxor (203 lsl 2);
  a := !a + 204 * 3 - 1; a := !a lxor (204 lsl 2);
  a := !a + 205 * 3 - 2; a := !a lxor (205 lsl 2);
  a := !a + 206 * 3 - 3; a := !a lxor (206 lsl 2);
  a := !a + 207 * 3 - 4; a := !a lxor (207 lsl 2);
  a := !a + 208 * 3 - 5; a := !a lxor (208 lsl 2);
  a := !a + 209 * 3 - 6; a := !a lxor (209 lsl 2);
  a := !a + 210 * 3 - 0; a := !a lxor (210 lsl 2);
  a := !a + 211 * 3 - 1; a := !a lxor (211 lsl 2);
  a := !a + 212 * 3 - 2; a := !a lxor (212 lsl 2);
  a := !a + 213 * 3 - 3; a := !a lxor (213 lsl 2);
  a := !a + 214 * 3 - 4; a := !a lxor (214 lsl 2);
  a := !a + 215 * 3 - 5; a := !a lxor (215 lsl 2);
  a := !a + 216 * 3 - 6; a := !a lxor (216 lsl 2);
  a := !a + 217 * 3 - 0; a := !a lxor (217 lsl 2);
  a := !a + 218 * 3 - 1; a := !a lxor (218 lsl 2);
  a := !a + 219 * 3 - 2; a := !a lxor (219 lsl 2);
  a := !a + 220 * 3 - 3; a := !a lxor (220 lsl 2);
  a := !a + 221 * 3 - 4; a := !a lxor (221 lsl 2);
  a := !a + 222 * 3 - 5; a := !a lxor (222 lsl 2);
  a := !a + 223 * 3 - 6; a := !a lxor (223 lsl 2);
  a := !a + 224 * 3 - 0; a := !a lxor (224 lsl 2);
  a := !a + 225 * 3 - 1; a := !a lxor (225 lsl 2);
  a := !a + 226 * 3 - 2; a := !a lxor (226 lsl 2);
  a := !a + 227 * 3 - 3; a := !a lxor (227 lsl 2);
  a := !a + 228 * 3 - 4; a := !a lxor (228 lsl 2);
  a := !a + 229 * 3 - 5; a := !a lxor (229 lsl 2);
  a := !a + 230 * 3 - 6; a := !a lxor (230 lsl 2);
  a := !a + 231 * 3 - 0; a := !a lxor (231 lsl 2);
  a := !a + 232 * 3 - 1; a := !a lxor (232 lsl 2);
  a := !a + 233 * 3 - 2; a := !a lxor (233 lsl 2);
  a := !a + 234 * 3 - 3; a := !a lxor (234 lsl 2);
  a := !a + 235 * 3 - 4; a := !a lxor (235 lsl 2);
  a := !a + 236 * 3 - 5; a := !a lxor (236 lsl 2);
  a := !a + 237 * 3 - 6; a := !a lxor (237 lsl 2);
  a := !a + 238 * 3 - 0; a := !a lxor (238 lsl 2);
  a := !a + 239 * 3 - 1; a := !a lxor (239 lsl 2);
  a := !a + 240 * 3 - 2; a := !a lxor (240 lsl 2);
  a := !a + 241 * 3 - 3; a := !a lxor (241 lsl 2);
  a := !a + 242 * 3 - 4; a := !a lxor (242 lsl 2);
  a := !a + 243 * 3 - 5; a := !a lxor (243 lsl 2);
  a := !a + 244 * 3 - 6; a := !a lxor (244 lsl 2);
  a := !a + 245 * 3 - 0; a := !a lxor (245 lsl 2);
  a := !a + 246 * 3 - 1; a := !a lxor (246 lsl 2);
  a := !a + 247 * 3 - 2; a := !a lxor (247 lsl 2);
  a := !a + 248 * 3 - 3; a := !a lxor (248 lsl 2);
  a := !a + 249 * 3 - 4; a := !a lxor (249 lsl 2);
  a := !a + 250 * 3 - 5; a := !a lxor (250 lsl 2);
  a := !a + 251 * 3 - 6; a := !a lxor (251 lsl 2);
  a := !a + 252 * 3 - 0; a := !a lxor (252 lsl 2);
  a := !a + 253 * 3 - 1; a := !a lxor (253 lsl 2);
  a := !a + 254 * 3 - 2; a := !a lxor (254 lsl 2);
  a := !a + 255 * 3 - 3; a := !a lxor (255 lsl 2);
  a := !a + 256 * 3 - 4; a := !a lxor (256 lsl 2);
  a := !a + 257 * 3 - 5; a := !a lxor (257 lsl 2);
  a := !a + 258 * 3 - 6; a := !a lxor (258 lsl 2);
  a := !a + 259 * 3 - 0; a := !a lxor (259 lsl 2);
  a := !a + 260 * 3 - 1; a := !a lxor (260 lsl 2);
  a := !a + 261 * 3 - 2; a := !a lxor (261 lsl 2);
  a := !a + 262 * 3 - 3; a := !a lxor (262 lsl 2);
  a := !a + 263 * 3 - 4; a := !a lxor (263 lsl 2);
  a := !a + 264 * 3 - 5; a := !a lxor (264 lsl 2);
  a := !a + 265 * 3 - 6; a := !a lxor (265 lsl 2);
  a := !a + 266 * 3 - 0; a := !a lxor (266 lsl 2);
  a := !a + 267 * 3 - 1; a := !a lxor (267 lsl 2);
  a := !a + 268 * 3 - 2; a := !a lxor (268 lsl 2);
  a := !a + 269 * 3 - 3; a := !a lxor (269 lsl 2);
  a := !a + 270 * 3 - 4; a := !a lxor (270 lsl 2);
  a := !a + 271 * 3 - 5; a := !a lxor (271 lsl 2);
  a := !a + 272 * 3 - 6; a := !a lxor (272 lsl 2);
  a := !a + 273 * 3 - 0; a := !a lxor (273 lsl 2);
  a := !a + 274 * 3 - 1; a := !a lxor (274 lsl 2);
  a := !a + 275 * 3 - 2; a := !a lxor (275 lsl 2);
  a := !a + 276 * 3 - 3; a := !a lxor (276 lsl 2);
  a := !a + 277 * 3 - 4; a := !a lxor (277 lsl 2);
  a := !a + 278 * 3 - 5; a := !a lxor (278 lsl 2);
  a := !a + 279 * 3 - 6; a := !a lxor (279 lsl 2);
  a := !a + 280 * 3 - 0; a := !a lxor (280 lsl 2);
  a := !a + 281 * 3 - 1; a := !a lxor (281 lsl 2);
  a := !a + 282 * 3 - 2; a := !a lxor (282 lsl 2);
  a := !a + 283 * 3 - 3; a := !a lxor (283 lsl 2);
  a := !a + 284 * 3 - 4; a := !a lxor (284 lsl 2);
  a := !a + 285 * 3 - 5; a := !a lxor (285 lsl 2);
  a := !a + 286 * 3 - 6; a := !a lxor (286 lsl 2);
  a := !a + 287 * 3 - 0; a := !a lxor (287 lsl 2);
  a := !a + 288 * 3 - 1; a := !a lxor (288 lsl 2);
  a := !a + 289 * 3 - 2; a := !a lxor (289 lsl 2);
  a := !a + 290 * 3 - 3; a := !a lxor (290 lsl 2);
  a := !a + 291 * 3 - 4; a := !a lxor (291 lsl 2);
  a := !a + 292 * 3 - 5; a := !a lxor (292 lsl 2);
  a := !a + 293 * 3 - 6; a := !a lxor (293 lsl 2);
  a := !a + 294 * 3 - 0; a := !a lxor (294 lsl 2);
  a := !a + 295 * 3 - 1; a := !a lxor (295 lsl 2);
  a := !a + 296 * 3 - 2; a := !a lxor (296 lsl 2);
  a := !a + 297 * 3 - 3; a := !a lxor (297 lsl 2);
  a := !a + 298 * 3 - 4; a := !a lxor (298 lsl 2);
  a := !a + 299 * 3 - 5; a := !a lxor (299 lsl 2);
  !a
let rec classify n = match n with
  | 0 -> 0 + n
  | 1 -> 1 + n
  | 2 -> 4 + n
  | 3 -> 9 + n
  | 4 -> 16 + n
  | 5 -> 25 + n
  | 6 -> 36 + n
  | 7 -> 49 + n
  | 8 -> 64 + n
  | 9 -> 81 + n
  | 10 -> 100 + n
  | 11 -> 121 + n
  | 12 -> 144 + n
  | 13 -> 169 + n
  | 14 -> 196 + n
  | 15 -> 225 + n
  | 16 -> 256 + n
  | 17 -> 289 + n
  | 18 -> 324 + n
  | 19 -> 361 + n
  | 20 -> 400 + n
  | 21 -> 441 + n
  | 22 -> 484 + n
  | 23 -> 529 + n
  | 24 -> 576 + n
  | 25 -> 625 + n
  | 26 -> 676 + n
  | 27 -> 729 + n
  | 28 -> 784 + n
  | 29 -> 841 + n
  | 30 -> 900 + n
  | 31 -> 961 + n
  | 32 -> 1024 + n
  | 33 -> 1089 + n
  | 34 -> 1156 + n
  | 35 -> 1225 + n
  | 36 -> 1296 + n
  | 37 -> 1369 + n
  | 38 -> 1444 + n
  | 39 -> 1521 + n
  | 40 -> 1600 + n
  | 41 -> 1681 + n
  | 42 -> 1764 + n
  | 43 -> 1849 + n
  | 44 -> 1936 + n
  | 45 -> 2025 + n
  | 46 -> 2116 + n
  | 47 -> 2209 + n
  | 48 -> 2304 + n
  | 49 -> 2401 + n
  | 50 -> 2500 + n
  | 51 -> 2601 + n
  | 52 -> 2704 + n
  | 53 -> 2809 + n
  | 54 -> 2916 + n
  | 55 -> 3025 + n
  | 56 -> 3136 + n
  | 57 -> 3249 + n
  | 58 -> 3364 + n
  | 59 -> 3481 + n
  | 60 -> 3600 + n
  | 61 -> 3721 + n
  | 62 -> 3844 + n
  | 63 -> 3969 + n
  | 64 -> 4096 + n
  | 65 -> 4225 + n
  | 66 -> 4356 + n
  | 67 -> 4489 + n
  | 68 -> 4624 + n
  | 69 -> 4761 + n
  | 70 -> 4900 + n
  | 71 -> 5041 + n
  | 72 -> 5184 + n
  | 73 -> 5329 + n
  | 74 -> 5476 + n
  | 75 -> 5625 + n
  | 76 -> 5776 + n
  | 77 -> 5929 + n
  | 78 -> 6084 + n
  | 79 -> 6241 + n
  | 80 -> 6400 + n
  | 81 -> 6561 + n
  | 82 -> 6724 + n
  | 83 -> 6889 + n
  | 84 -> 7056 + n
  | 85 -> 7225 + n
  | 86 -> 7396 + n
  | 87 -> 7569 + n
  | 88 -> 7744 + n
  | 89 -> 7921 + n
  | 90 -> 8100 + n
  | 91 -> 8281 + n
  | 92 -> 8464 + n
  | 93 -> 8649 + n
  | 94 -> 8836 + n
  | 95 -> 9025 + n
  | 96 -> 9216 + n
  | 97 -> 9409 + n
  | 98 -> 9604 + n
  | 99 -> 9801 + n
  | 100 -> 10000 + n
  | 101 -> 10201 + n
  | 102 -> 10404 + n
  | 103 -> 10609 + n
  | 104 -> 10816 + n
  | 105 -> 11025 + n
  | 106 -> 11236 + n
  | 107 -> 11449 + n
  | 108 -> 11664 + n
  | 109 -> 11881 + n
  | 110 -> 12100 + n
  | 111 -> 12321 + n
  | 112 -> 12544 + n
  | 113 -> 12769 + n
  | 114 -> 12996 + n
  | 115 -> 13225 + n
  | 116 -> 13456 + n
  | 117 -> 13689 + n
  | 118 -> 13924 + n
  | 119 -> 14161 + n
  | 120 -> 14400 + n
  | 121 -> 14641 + n
  | 122 -> 14884 + n
  | 123 -> 15129 + n
  | 124 -> 15376 + n
  | 125 -> 15625 + n
  | 126 -> 15876 + n
  | 127 -> 16129 + n
  | 128 -> 16384 + n
  | 129 -> 16641 + n
  | 130 -> 16900 + n
  | 131 -> 17161 + n
  | 132 -> 17424 + n
  | 133 -> 17689 + n
  | 134 -> 17956 + n
  | 135 -> 18225 + n
  | 136 -> 18496 + n
  | 137 -> 18769 + n
  | 138 -> 19044 + n
  | 139 -> 19321 + n
  | 140 -> 19600 + n
  | 141 -> 19881 + n
  | 142 -> 20164 + n
  | 143 -> 20449 + n
  | 144 -> 20736 + n
  | 145 -> 21025 + n
  | 146 -> 21316 + n
  | 147 -> 21609 + n
  | 148 -> 21904 + n
  | 149 -> 22201 + n
  | 150 -> 22500 + n
  | 151 -> 22801 + n
  | 152 -> 23104 + n
  | 153 -> 23409 + n
  | 154 -> 23716 + n
  | 155 -> 24025 + n
  | 156 -> 24336 + n
  | 157 -> 24649 + n
  | 158 -> 24964 + n
  | 159 -> 25281 + n
  | 160 -> 25600 + n
  | 161 -> 25921 + n
  | 162 -> 26244 + n
  | 163 -> 26569 + n
  | 164 -> 26896 + n
  | 165 -> 27225 + n
  | 166 -> 27556 + n
  | 167 -> 27889 + n
  | 168 -> 28224 + n
  | 169 -> 28561 + n
  | 170 -> 28900 + n
  | 171 -> 29241 + n
  | 172 -> 29584 + n
  | 173 -> 29929 + n
  | 174 -> 30276 + n
  | 175 -> 30625 + n
  | 176 -> 30976 + n
  | 177 -> 31329 + n
  | 178 -> 31684 + n
  | 179 -> 32041 + n
  | 180 -> 32400 + n
  | 181 -> 32761 + n
  | 182 -> 33124 + n
  | 183 -> 33489 + n
  | 184 -> 33856 + n
  | 185 -> 34225 + n
  | 186 -> 34596 + n
  | 187 -> 34969 + n
  | 188 -> 35344 + n
  | 189 -> 35721 + n
  | 190 -> 36100 + n
  | 191 -> 36481 + n
  | 192 -> 36864 + n
  | 193 -> 37249 + n
  | 194 -> 37636 + n
  | 195 -> 38025 + n
  | 196 -> 38416 + n
  | 197 -> 38809 + n
  | 198 -> 39204 + n
  | 199 -> 39601 + n
  | _ -> if n > 200 then classify (n-200) + 1 else -1
let rec loop n acc =
  if n = 0 then acc else
  let y = acc + n * 1 - 0 + n * 2 - 1 + n * 3 - 2 + n * 4 - 3 + n * 5 - 4 + n * 6 - 5 + n * 7 - 6 + n * 8 - 7 + n * 9 - 8 + n * 10 - 9 + n * 11 - 10 + n * 12 - 11 + n * 13 - 12 + n * 14 - 13 + n * 15 - 14 + n * 16 - 15 + n * 17 - 16 + n * 18 - 17 + n * 19 - 18 + n * 20 - 19 + n * 21 - 20 + n * 22 - 21 + n * 23 - 22 + n * 24 - 23 + n * 25 - 24 + n * 26 - 25 + n * 27 - 26 + n * 28 - 27 + n * 29 - 28 + n * 30 - 29 + n * 31 - 30 + n * 32 - 31 + n * 33 - 32 + n * 34 - 33 + n * 35 - 34 + n * 36 - 35 + n * 37 - 36 + n * 38 - 37 + n * 39 - 38 + n * 40 - 39 + n * 41 - 40 + n * 42 - 41 + n * 43 - 42 + n * 44 - 43 + n * 45 - 44 + n * 46 - 45 + n * 47 - 46 + n * 48 - 47 + n * 49 - 48 + n * 50 - 49 + n * 51 - 50 + n * 52 - 51 + n * 53 - 52 + n * 54 - 53 + n * 55 - 54 + n * 56 - 55 + n * 57 - 56 + n * 58 - 57 + n * 59 - 58 + n * 60 - 59 in
  loop (n-1) (y mod 1000003)
let () =
  print_int (big 5); print_newline ();
  print_int (classify 450); print_newline ();
  print_int (loop 100000 0); print_newline ()
