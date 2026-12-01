#include "pose.h"

namespace {
#define DIM 18
#define EDIM 18
#define MEDIM 18
typedef void (*Hfun)(double *, double *, double *);
const static double MAHA_THRESH_4 = 7.814727903251177;
const static double MAHA_THRESH_10 = 7.814727903251177;
const static double MAHA_THRESH_13 = 7.814727903251177;
const static double MAHA_THRESH_14 = 7.814727903251177;

/******************************************************************************
 *                      Code generated with SymPy 1.14.0                      *
 *                                                                            *
 *              See http://www.sympy.org/ for more information.               *
 *                                                                            *
 *                         This file is part of 'ekf'                         *
 ******************************************************************************/
void err_fun(double *nom_x, double *delta_x, double *out_3166350878133105159) {
   out_3166350878133105159[0] = delta_x[0] + nom_x[0];
   out_3166350878133105159[1] = delta_x[1] + nom_x[1];
   out_3166350878133105159[2] = delta_x[2] + nom_x[2];
   out_3166350878133105159[3] = delta_x[3] + nom_x[3];
   out_3166350878133105159[4] = delta_x[4] + nom_x[4];
   out_3166350878133105159[5] = delta_x[5] + nom_x[5];
   out_3166350878133105159[6] = delta_x[6] + nom_x[6];
   out_3166350878133105159[7] = delta_x[7] + nom_x[7];
   out_3166350878133105159[8] = delta_x[8] + nom_x[8];
   out_3166350878133105159[9] = delta_x[9] + nom_x[9];
   out_3166350878133105159[10] = delta_x[10] + nom_x[10];
   out_3166350878133105159[11] = delta_x[11] + nom_x[11];
   out_3166350878133105159[12] = delta_x[12] + nom_x[12];
   out_3166350878133105159[13] = delta_x[13] + nom_x[13];
   out_3166350878133105159[14] = delta_x[14] + nom_x[14];
   out_3166350878133105159[15] = delta_x[15] + nom_x[15];
   out_3166350878133105159[16] = delta_x[16] + nom_x[16];
   out_3166350878133105159[17] = delta_x[17] + nom_x[17];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_6765328247498387746) {
   out_6765328247498387746[0] = -nom_x[0] + true_x[0];
   out_6765328247498387746[1] = -nom_x[1] + true_x[1];
   out_6765328247498387746[2] = -nom_x[2] + true_x[2];
   out_6765328247498387746[3] = -nom_x[3] + true_x[3];
   out_6765328247498387746[4] = -nom_x[4] + true_x[4];
   out_6765328247498387746[5] = -nom_x[5] + true_x[5];
   out_6765328247498387746[6] = -nom_x[6] + true_x[6];
   out_6765328247498387746[7] = -nom_x[7] + true_x[7];
   out_6765328247498387746[8] = -nom_x[8] + true_x[8];
   out_6765328247498387746[9] = -nom_x[9] + true_x[9];
   out_6765328247498387746[10] = -nom_x[10] + true_x[10];
   out_6765328247498387746[11] = -nom_x[11] + true_x[11];
   out_6765328247498387746[12] = -nom_x[12] + true_x[12];
   out_6765328247498387746[13] = -nom_x[13] + true_x[13];
   out_6765328247498387746[14] = -nom_x[14] + true_x[14];
   out_6765328247498387746[15] = -nom_x[15] + true_x[15];
   out_6765328247498387746[16] = -nom_x[16] + true_x[16];
   out_6765328247498387746[17] = -nom_x[17] + true_x[17];
}
void H_mod_fun(double *state, double *out_2745720100222694708) {
   out_2745720100222694708[0] = 1.0;
   out_2745720100222694708[1] = 0.0;
   out_2745720100222694708[2] = 0.0;
   out_2745720100222694708[3] = 0.0;
   out_2745720100222694708[4] = 0.0;
   out_2745720100222694708[5] = 0.0;
   out_2745720100222694708[6] = 0.0;
   out_2745720100222694708[7] = 0.0;
   out_2745720100222694708[8] = 0.0;
   out_2745720100222694708[9] = 0.0;
   out_2745720100222694708[10] = 0.0;
   out_2745720100222694708[11] = 0.0;
   out_2745720100222694708[12] = 0.0;
   out_2745720100222694708[13] = 0.0;
   out_2745720100222694708[14] = 0.0;
   out_2745720100222694708[15] = 0.0;
   out_2745720100222694708[16] = 0.0;
   out_2745720100222694708[17] = 0.0;
   out_2745720100222694708[18] = 0.0;
   out_2745720100222694708[19] = 1.0;
   out_2745720100222694708[20] = 0.0;
   out_2745720100222694708[21] = 0.0;
   out_2745720100222694708[22] = 0.0;
   out_2745720100222694708[23] = 0.0;
   out_2745720100222694708[24] = 0.0;
   out_2745720100222694708[25] = 0.0;
   out_2745720100222694708[26] = 0.0;
   out_2745720100222694708[27] = 0.0;
   out_2745720100222694708[28] = 0.0;
   out_2745720100222694708[29] = 0.0;
   out_2745720100222694708[30] = 0.0;
   out_2745720100222694708[31] = 0.0;
   out_2745720100222694708[32] = 0.0;
   out_2745720100222694708[33] = 0.0;
   out_2745720100222694708[34] = 0.0;
   out_2745720100222694708[35] = 0.0;
   out_2745720100222694708[36] = 0.0;
   out_2745720100222694708[37] = 0.0;
   out_2745720100222694708[38] = 1.0;
   out_2745720100222694708[39] = 0.0;
   out_2745720100222694708[40] = 0.0;
   out_2745720100222694708[41] = 0.0;
   out_2745720100222694708[42] = 0.0;
   out_2745720100222694708[43] = 0.0;
   out_2745720100222694708[44] = 0.0;
   out_2745720100222694708[45] = 0.0;
   out_2745720100222694708[46] = 0.0;
   out_2745720100222694708[47] = 0.0;
   out_2745720100222694708[48] = 0.0;
   out_2745720100222694708[49] = 0.0;
   out_2745720100222694708[50] = 0.0;
   out_2745720100222694708[51] = 0.0;
   out_2745720100222694708[52] = 0.0;
   out_2745720100222694708[53] = 0.0;
   out_2745720100222694708[54] = 0.0;
   out_2745720100222694708[55] = 0.0;
   out_2745720100222694708[56] = 0.0;
   out_2745720100222694708[57] = 1.0;
   out_2745720100222694708[58] = 0.0;
   out_2745720100222694708[59] = 0.0;
   out_2745720100222694708[60] = 0.0;
   out_2745720100222694708[61] = 0.0;
   out_2745720100222694708[62] = 0.0;
   out_2745720100222694708[63] = 0.0;
   out_2745720100222694708[64] = 0.0;
   out_2745720100222694708[65] = 0.0;
   out_2745720100222694708[66] = 0.0;
   out_2745720100222694708[67] = 0.0;
   out_2745720100222694708[68] = 0.0;
   out_2745720100222694708[69] = 0.0;
   out_2745720100222694708[70] = 0.0;
   out_2745720100222694708[71] = 0.0;
   out_2745720100222694708[72] = 0.0;
   out_2745720100222694708[73] = 0.0;
   out_2745720100222694708[74] = 0.0;
   out_2745720100222694708[75] = 0.0;
   out_2745720100222694708[76] = 1.0;
   out_2745720100222694708[77] = 0.0;
   out_2745720100222694708[78] = 0.0;
   out_2745720100222694708[79] = 0.0;
   out_2745720100222694708[80] = 0.0;
   out_2745720100222694708[81] = 0.0;
   out_2745720100222694708[82] = 0.0;
   out_2745720100222694708[83] = 0.0;
   out_2745720100222694708[84] = 0.0;
   out_2745720100222694708[85] = 0.0;
   out_2745720100222694708[86] = 0.0;
   out_2745720100222694708[87] = 0.0;
   out_2745720100222694708[88] = 0.0;
   out_2745720100222694708[89] = 0.0;
   out_2745720100222694708[90] = 0.0;
   out_2745720100222694708[91] = 0.0;
   out_2745720100222694708[92] = 0.0;
   out_2745720100222694708[93] = 0.0;
   out_2745720100222694708[94] = 0.0;
   out_2745720100222694708[95] = 1.0;
   out_2745720100222694708[96] = 0.0;
   out_2745720100222694708[97] = 0.0;
   out_2745720100222694708[98] = 0.0;
   out_2745720100222694708[99] = 0.0;
   out_2745720100222694708[100] = 0.0;
   out_2745720100222694708[101] = 0.0;
   out_2745720100222694708[102] = 0.0;
   out_2745720100222694708[103] = 0.0;
   out_2745720100222694708[104] = 0.0;
   out_2745720100222694708[105] = 0.0;
   out_2745720100222694708[106] = 0.0;
   out_2745720100222694708[107] = 0.0;
   out_2745720100222694708[108] = 0.0;
   out_2745720100222694708[109] = 0.0;
   out_2745720100222694708[110] = 0.0;
   out_2745720100222694708[111] = 0.0;
   out_2745720100222694708[112] = 0.0;
   out_2745720100222694708[113] = 0.0;
   out_2745720100222694708[114] = 1.0;
   out_2745720100222694708[115] = 0.0;
   out_2745720100222694708[116] = 0.0;
   out_2745720100222694708[117] = 0.0;
   out_2745720100222694708[118] = 0.0;
   out_2745720100222694708[119] = 0.0;
   out_2745720100222694708[120] = 0.0;
   out_2745720100222694708[121] = 0.0;
   out_2745720100222694708[122] = 0.0;
   out_2745720100222694708[123] = 0.0;
   out_2745720100222694708[124] = 0.0;
   out_2745720100222694708[125] = 0.0;
   out_2745720100222694708[126] = 0.0;
   out_2745720100222694708[127] = 0.0;
   out_2745720100222694708[128] = 0.0;
   out_2745720100222694708[129] = 0.0;
   out_2745720100222694708[130] = 0.0;
   out_2745720100222694708[131] = 0.0;
   out_2745720100222694708[132] = 0.0;
   out_2745720100222694708[133] = 1.0;
   out_2745720100222694708[134] = 0.0;
   out_2745720100222694708[135] = 0.0;
   out_2745720100222694708[136] = 0.0;
   out_2745720100222694708[137] = 0.0;
   out_2745720100222694708[138] = 0.0;
   out_2745720100222694708[139] = 0.0;
   out_2745720100222694708[140] = 0.0;
   out_2745720100222694708[141] = 0.0;
   out_2745720100222694708[142] = 0.0;
   out_2745720100222694708[143] = 0.0;
   out_2745720100222694708[144] = 0.0;
   out_2745720100222694708[145] = 0.0;
   out_2745720100222694708[146] = 0.0;
   out_2745720100222694708[147] = 0.0;
   out_2745720100222694708[148] = 0.0;
   out_2745720100222694708[149] = 0.0;
   out_2745720100222694708[150] = 0.0;
   out_2745720100222694708[151] = 0.0;
   out_2745720100222694708[152] = 1.0;
   out_2745720100222694708[153] = 0.0;
   out_2745720100222694708[154] = 0.0;
   out_2745720100222694708[155] = 0.0;
   out_2745720100222694708[156] = 0.0;
   out_2745720100222694708[157] = 0.0;
   out_2745720100222694708[158] = 0.0;
   out_2745720100222694708[159] = 0.0;
   out_2745720100222694708[160] = 0.0;
   out_2745720100222694708[161] = 0.0;
   out_2745720100222694708[162] = 0.0;
   out_2745720100222694708[163] = 0.0;
   out_2745720100222694708[164] = 0.0;
   out_2745720100222694708[165] = 0.0;
   out_2745720100222694708[166] = 0.0;
   out_2745720100222694708[167] = 0.0;
   out_2745720100222694708[168] = 0.0;
   out_2745720100222694708[169] = 0.0;
   out_2745720100222694708[170] = 0.0;
   out_2745720100222694708[171] = 1.0;
   out_2745720100222694708[172] = 0.0;
   out_2745720100222694708[173] = 0.0;
   out_2745720100222694708[174] = 0.0;
   out_2745720100222694708[175] = 0.0;
   out_2745720100222694708[176] = 0.0;
   out_2745720100222694708[177] = 0.0;
   out_2745720100222694708[178] = 0.0;
   out_2745720100222694708[179] = 0.0;
   out_2745720100222694708[180] = 0.0;
   out_2745720100222694708[181] = 0.0;
   out_2745720100222694708[182] = 0.0;
   out_2745720100222694708[183] = 0.0;
   out_2745720100222694708[184] = 0.0;
   out_2745720100222694708[185] = 0.0;
   out_2745720100222694708[186] = 0.0;
   out_2745720100222694708[187] = 0.0;
   out_2745720100222694708[188] = 0.0;
   out_2745720100222694708[189] = 0.0;
   out_2745720100222694708[190] = 1.0;
   out_2745720100222694708[191] = 0.0;
   out_2745720100222694708[192] = 0.0;
   out_2745720100222694708[193] = 0.0;
   out_2745720100222694708[194] = 0.0;
   out_2745720100222694708[195] = 0.0;
   out_2745720100222694708[196] = 0.0;
   out_2745720100222694708[197] = 0.0;
   out_2745720100222694708[198] = 0.0;
   out_2745720100222694708[199] = 0.0;
   out_2745720100222694708[200] = 0.0;
   out_2745720100222694708[201] = 0.0;
   out_2745720100222694708[202] = 0.0;
   out_2745720100222694708[203] = 0.0;
   out_2745720100222694708[204] = 0.0;
   out_2745720100222694708[205] = 0.0;
   out_2745720100222694708[206] = 0.0;
   out_2745720100222694708[207] = 0.0;
   out_2745720100222694708[208] = 0.0;
   out_2745720100222694708[209] = 1.0;
   out_2745720100222694708[210] = 0.0;
   out_2745720100222694708[211] = 0.0;
   out_2745720100222694708[212] = 0.0;
   out_2745720100222694708[213] = 0.0;
   out_2745720100222694708[214] = 0.0;
   out_2745720100222694708[215] = 0.0;
   out_2745720100222694708[216] = 0.0;
   out_2745720100222694708[217] = 0.0;
   out_2745720100222694708[218] = 0.0;
   out_2745720100222694708[219] = 0.0;
   out_2745720100222694708[220] = 0.0;
   out_2745720100222694708[221] = 0.0;
   out_2745720100222694708[222] = 0.0;
   out_2745720100222694708[223] = 0.0;
   out_2745720100222694708[224] = 0.0;
   out_2745720100222694708[225] = 0.0;
   out_2745720100222694708[226] = 0.0;
   out_2745720100222694708[227] = 0.0;
   out_2745720100222694708[228] = 1.0;
   out_2745720100222694708[229] = 0.0;
   out_2745720100222694708[230] = 0.0;
   out_2745720100222694708[231] = 0.0;
   out_2745720100222694708[232] = 0.0;
   out_2745720100222694708[233] = 0.0;
   out_2745720100222694708[234] = 0.0;
   out_2745720100222694708[235] = 0.0;
   out_2745720100222694708[236] = 0.0;
   out_2745720100222694708[237] = 0.0;
   out_2745720100222694708[238] = 0.0;
   out_2745720100222694708[239] = 0.0;
   out_2745720100222694708[240] = 0.0;
   out_2745720100222694708[241] = 0.0;
   out_2745720100222694708[242] = 0.0;
   out_2745720100222694708[243] = 0.0;
   out_2745720100222694708[244] = 0.0;
   out_2745720100222694708[245] = 0.0;
   out_2745720100222694708[246] = 0.0;
   out_2745720100222694708[247] = 1.0;
   out_2745720100222694708[248] = 0.0;
   out_2745720100222694708[249] = 0.0;
   out_2745720100222694708[250] = 0.0;
   out_2745720100222694708[251] = 0.0;
   out_2745720100222694708[252] = 0.0;
   out_2745720100222694708[253] = 0.0;
   out_2745720100222694708[254] = 0.0;
   out_2745720100222694708[255] = 0.0;
   out_2745720100222694708[256] = 0.0;
   out_2745720100222694708[257] = 0.0;
   out_2745720100222694708[258] = 0.0;
   out_2745720100222694708[259] = 0.0;
   out_2745720100222694708[260] = 0.0;
   out_2745720100222694708[261] = 0.0;
   out_2745720100222694708[262] = 0.0;
   out_2745720100222694708[263] = 0.0;
   out_2745720100222694708[264] = 0.0;
   out_2745720100222694708[265] = 0.0;
   out_2745720100222694708[266] = 1.0;
   out_2745720100222694708[267] = 0.0;
   out_2745720100222694708[268] = 0.0;
   out_2745720100222694708[269] = 0.0;
   out_2745720100222694708[270] = 0.0;
   out_2745720100222694708[271] = 0.0;
   out_2745720100222694708[272] = 0.0;
   out_2745720100222694708[273] = 0.0;
   out_2745720100222694708[274] = 0.0;
   out_2745720100222694708[275] = 0.0;
   out_2745720100222694708[276] = 0.0;
   out_2745720100222694708[277] = 0.0;
   out_2745720100222694708[278] = 0.0;
   out_2745720100222694708[279] = 0.0;
   out_2745720100222694708[280] = 0.0;
   out_2745720100222694708[281] = 0.0;
   out_2745720100222694708[282] = 0.0;
   out_2745720100222694708[283] = 0.0;
   out_2745720100222694708[284] = 0.0;
   out_2745720100222694708[285] = 1.0;
   out_2745720100222694708[286] = 0.0;
   out_2745720100222694708[287] = 0.0;
   out_2745720100222694708[288] = 0.0;
   out_2745720100222694708[289] = 0.0;
   out_2745720100222694708[290] = 0.0;
   out_2745720100222694708[291] = 0.0;
   out_2745720100222694708[292] = 0.0;
   out_2745720100222694708[293] = 0.0;
   out_2745720100222694708[294] = 0.0;
   out_2745720100222694708[295] = 0.0;
   out_2745720100222694708[296] = 0.0;
   out_2745720100222694708[297] = 0.0;
   out_2745720100222694708[298] = 0.0;
   out_2745720100222694708[299] = 0.0;
   out_2745720100222694708[300] = 0.0;
   out_2745720100222694708[301] = 0.0;
   out_2745720100222694708[302] = 0.0;
   out_2745720100222694708[303] = 0.0;
   out_2745720100222694708[304] = 1.0;
   out_2745720100222694708[305] = 0.0;
   out_2745720100222694708[306] = 0.0;
   out_2745720100222694708[307] = 0.0;
   out_2745720100222694708[308] = 0.0;
   out_2745720100222694708[309] = 0.0;
   out_2745720100222694708[310] = 0.0;
   out_2745720100222694708[311] = 0.0;
   out_2745720100222694708[312] = 0.0;
   out_2745720100222694708[313] = 0.0;
   out_2745720100222694708[314] = 0.0;
   out_2745720100222694708[315] = 0.0;
   out_2745720100222694708[316] = 0.0;
   out_2745720100222694708[317] = 0.0;
   out_2745720100222694708[318] = 0.0;
   out_2745720100222694708[319] = 0.0;
   out_2745720100222694708[320] = 0.0;
   out_2745720100222694708[321] = 0.0;
   out_2745720100222694708[322] = 0.0;
   out_2745720100222694708[323] = 1.0;
}
void f_fun(double *state, double dt, double *out_8254528685838972398) {
   out_8254528685838972398[0] = atan2((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), -(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]));
   out_8254528685838972398[1] = asin(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]));
   out_8254528685838972398[2] = atan2(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), -(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]));
   out_8254528685838972398[3] = dt*state[12] + state[3];
   out_8254528685838972398[4] = dt*state[13] + state[4];
   out_8254528685838972398[5] = dt*state[14] + state[5];
   out_8254528685838972398[6] = state[6];
   out_8254528685838972398[7] = state[7];
   out_8254528685838972398[8] = state[8];
   out_8254528685838972398[9] = state[9];
   out_8254528685838972398[10] = state[10];
   out_8254528685838972398[11] = state[11];
   out_8254528685838972398[12] = state[12];
   out_8254528685838972398[13] = state[13];
   out_8254528685838972398[14] = state[14];
   out_8254528685838972398[15] = state[15];
   out_8254528685838972398[16] = state[16];
   out_8254528685838972398[17] = state[17];
}
void F_fun(double *state, double dt, double *out_2907353862481718620) {
   out_2907353862481718620[0] = ((-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*cos(state[0])*cos(state[1]) - sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*cos(state[0])*cos(state[1]) - sin(dt*state[6])*sin(state[0])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_2907353862481718620[1] = ((-sin(dt*state[6])*sin(dt*state[8]) - sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*cos(state[1]) - (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*sin(state[1]) - sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(state[0]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*sin(state[1]) + (-sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) + sin(dt*state[8])*cos(dt*state[6]))*cos(state[1]) - sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(state[0]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_2907353862481718620[2] = 0;
   out_2907353862481718620[3] = 0;
   out_2907353862481718620[4] = 0;
   out_2907353862481718620[5] = 0;
   out_2907353862481718620[6] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(dt*cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) - dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_2907353862481718620[7] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*sin(dt*state[7])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[6])*sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) - dt*sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[7])*cos(dt*state[6])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[8])*sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]) - dt*sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_2907353862481718620[8] = ((dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((dt*sin(dt*state[6])*sin(dt*state[8]) + dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_2907353862481718620[9] = 0;
   out_2907353862481718620[10] = 0;
   out_2907353862481718620[11] = 0;
   out_2907353862481718620[12] = 0;
   out_2907353862481718620[13] = 0;
   out_2907353862481718620[14] = 0;
   out_2907353862481718620[15] = 0;
   out_2907353862481718620[16] = 0;
   out_2907353862481718620[17] = 0;
   out_2907353862481718620[18] = (-sin(dt*state[7])*sin(state[0])*cos(state[1]) - sin(dt*state[8])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_2907353862481718620[19] = (-sin(dt*state[7])*sin(state[1])*cos(state[0]) + sin(dt*state[8])*sin(state[0])*sin(state[1])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_2907353862481718620[20] = 0;
   out_2907353862481718620[21] = 0;
   out_2907353862481718620[22] = 0;
   out_2907353862481718620[23] = 0;
   out_2907353862481718620[24] = 0;
   out_2907353862481718620[25] = (dt*sin(dt*state[7])*sin(dt*state[8])*sin(state[0])*cos(state[1]) - dt*sin(dt*state[7])*sin(state[1])*cos(dt*state[8]) + dt*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_2907353862481718620[26] = (-dt*sin(dt*state[8])*sin(state[1])*cos(dt*state[7]) - dt*sin(state[0])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_2907353862481718620[27] = 0;
   out_2907353862481718620[28] = 0;
   out_2907353862481718620[29] = 0;
   out_2907353862481718620[30] = 0;
   out_2907353862481718620[31] = 0;
   out_2907353862481718620[32] = 0;
   out_2907353862481718620[33] = 0;
   out_2907353862481718620[34] = 0;
   out_2907353862481718620[35] = 0;
   out_2907353862481718620[36] = ((sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_2907353862481718620[37] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-sin(dt*state[7])*sin(state[2])*cos(state[0])*cos(state[1]) + sin(dt*state[8])*sin(state[0])*sin(state[2])*cos(dt*state[7])*cos(state[1]) - sin(state[1])*sin(state[2])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(-sin(dt*state[7])*cos(state[0])*cos(state[1])*cos(state[2]) + sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1])*cos(state[2]) - sin(state[1])*cos(dt*state[7])*cos(dt*state[8])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_2907353862481718620[38] = ((-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (-sin(state[0])*sin(state[1])*sin(state[2]) - cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_2907353862481718620[39] = 0;
   out_2907353862481718620[40] = 0;
   out_2907353862481718620[41] = 0;
   out_2907353862481718620[42] = 0;
   out_2907353862481718620[43] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(dt*(sin(state[0])*cos(state[2]) - sin(state[1])*sin(state[2])*cos(state[0]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*sin(state[2])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(dt*(-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_2907353862481718620[44] = (dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*sin(state[2])*cos(dt*state[7])*cos(state[1]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + (dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[7])*cos(state[1])*cos(state[2]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_2907353862481718620[45] = 0;
   out_2907353862481718620[46] = 0;
   out_2907353862481718620[47] = 0;
   out_2907353862481718620[48] = 0;
   out_2907353862481718620[49] = 0;
   out_2907353862481718620[50] = 0;
   out_2907353862481718620[51] = 0;
   out_2907353862481718620[52] = 0;
   out_2907353862481718620[53] = 0;
   out_2907353862481718620[54] = 0;
   out_2907353862481718620[55] = 0;
   out_2907353862481718620[56] = 0;
   out_2907353862481718620[57] = 1;
   out_2907353862481718620[58] = 0;
   out_2907353862481718620[59] = 0;
   out_2907353862481718620[60] = 0;
   out_2907353862481718620[61] = 0;
   out_2907353862481718620[62] = 0;
   out_2907353862481718620[63] = 0;
   out_2907353862481718620[64] = 0;
   out_2907353862481718620[65] = 0;
   out_2907353862481718620[66] = dt;
   out_2907353862481718620[67] = 0;
   out_2907353862481718620[68] = 0;
   out_2907353862481718620[69] = 0;
   out_2907353862481718620[70] = 0;
   out_2907353862481718620[71] = 0;
   out_2907353862481718620[72] = 0;
   out_2907353862481718620[73] = 0;
   out_2907353862481718620[74] = 0;
   out_2907353862481718620[75] = 0;
   out_2907353862481718620[76] = 1;
   out_2907353862481718620[77] = 0;
   out_2907353862481718620[78] = 0;
   out_2907353862481718620[79] = 0;
   out_2907353862481718620[80] = 0;
   out_2907353862481718620[81] = 0;
   out_2907353862481718620[82] = 0;
   out_2907353862481718620[83] = 0;
   out_2907353862481718620[84] = 0;
   out_2907353862481718620[85] = dt;
   out_2907353862481718620[86] = 0;
   out_2907353862481718620[87] = 0;
   out_2907353862481718620[88] = 0;
   out_2907353862481718620[89] = 0;
   out_2907353862481718620[90] = 0;
   out_2907353862481718620[91] = 0;
   out_2907353862481718620[92] = 0;
   out_2907353862481718620[93] = 0;
   out_2907353862481718620[94] = 0;
   out_2907353862481718620[95] = 1;
   out_2907353862481718620[96] = 0;
   out_2907353862481718620[97] = 0;
   out_2907353862481718620[98] = 0;
   out_2907353862481718620[99] = 0;
   out_2907353862481718620[100] = 0;
   out_2907353862481718620[101] = 0;
   out_2907353862481718620[102] = 0;
   out_2907353862481718620[103] = 0;
   out_2907353862481718620[104] = dt;
   out_2907353862481718620[105] = 0;
   out_2907353862481718620[106] = 0;
   out_2907353862481718620[107] = 0;
   out_2907353862481718620[108] = 0;
   out_2907353862481718620[109] = 0;
   out_2907353862481718620[110] = 0;
   out_2907353862481718620[111] = 0;
   out_2907353862481718620[112] = 0;
   out_2907353862481718620[113] = 0;
   out_2907353862481718620[114] = 1;
   out_2907353862481718620[115] = 0;
   out_2907353862481718620[116] = 0;
   out_2907353862481718620[117] = 0;
   out_2907353862481718620[118] = 0;
   out_2907353862481718620[119] = 0;
   out_2907353862481718620[120] = 0;
   out_2907353862481718620[121] = 0;
   out_2907353862481718620[122] = 0;
   out_2907353862481718620[123] = 0;
   out_2907353862481718620[124] = 0;
   out_2907353862481718620[125] = 0;
   out_2907353862481718620[126] = 0;
   out_2907353862481718620[127] = 0;
   out_2907353862481718620[128] = 0;
   out_2907353862481718620[129] = 0;
   out_2907353862481718620[130] = 0;
   out_2907353862481718620[131] = 0;
   out_2907353862481718620[132] = 0;
   out_2907353862481718620[133] = 1;
   out_2907353862481718620[134] = 0;
   out_2907353862481718620[135] = 0;
   out_2907353862481718620[136] = 0;
   out_2907353862481718620[137] = 0;
   out_2907353862481718620[138] = 0;
   out_2907353862481718620[139] = 0;
   out_2907353862481718620[140] = 0;
   out_2907353862481718620[141] = 0;
   out_2907353862481718620[142] = 0;
   out_2907353862481718620[143] = 0;
   out_2907353862481718620[144] = 0;
   out_2907353862481718620[145] = 0;
   out_2907353862481718620[146] = 0;
   out_2907353862481718620[147] = 0;
   out_2907353862481718620[148] = 0;
   out_2907353862481718620[149] = 0;
   out_2907353862481718620[150] = 0;
   out_2907353862481718620[151] = 0;
   out_2907353862481718620[152] = 1;
   out_2907353862481718620[153] = 0;
   out_2907353862481718620[154] = 0;
   out_2907353862481718620[155] = 0;
   out_2907353862481718620[156] = 0;
   out_2907353862481718620[157] = 0;
   out_2907353862481718620[158] = 0;
   out_2907353862481718620[159] = 0;
   out_2907353862481718620[160] = 0;
   out_2907353862481718620[161] = 0;
   out_2907353862481718620[162] = 0;
   out_2907353862481718620[163] = 0;
   out_2907353862481718620[164] = 0;
   out_2907353862481718620[165] = 0;
   out_2907353862481718620[166] = 0;
   out_2907353862481718620[167] = 0;
   out_2907353862481718620[168] = 0;
   out_2907353862481718620[169] = 0;
   out_2907353862481718620[170] = 0;
   out_2907353862481718620[171] = 1;
   out_2907353862481718620[172] = 0;
   out_2907353862481718620[173] = 0;
   out_2907353862481718620[174] = 0;
   out_2907353862481718620[175] = 0;
   out_2907353862481718620[176] = 0;
   out_2907353862481718620[177] = 0;
   out_2907353862481718620[178] = 0;
   out_2907353862481718620[179] = 0;
   out_2907353862481718620[180] = 0;
   out_2907353862481718620[181] = 0;
   out_2907353862481718620[182] = 0;
   out_2907353862481718620[183] = 0;
   out_2907353862481718620[184] = 0;
   out_2907353862481718620[185] = 0;
   out_2907353862481718620[186] = 0;
   out_2907353862481718620[187] = 0;
   out_2907353862481718620[188] = 0;
   out_2907353862481718620[189] = 0;
   out_2907353862481718620[190] = 1;
   out_2907353862481718620[191] = 0;
   out_2907353862481718620[192] = 0;
   out_2907353862481718620[193] = 0;
   out_2907353862481718620[194] = 0;
   out_2907353862481718620[195] = 0;
   out_2907353862481718620[196] = 0;
   out_2907353862481718620[197] = 0;
   out_2907353862481718620[198] = 0;
   out_2907353862481718620[199] = 0;
   out_2907353862481718620[200] = 0;
   out_2907353862481718620[201] = 0;
   out_2907353862481718620[202] = 0;
   out_2907353862481718620[203] = 0;
   out_2907353862481718620[204] = 0;
   out_2907353862481718620[205] = 0;
   out_2907353862481718620[206] = 0;
   out_2907353862481718620[207] = 0;
   out_2907353862481718620[208] = 0;
   out_2907353862481718620[209] = 1;
   out_2907353862481718620[210] = 0;
   out_2907353862481718620[211] = 0;
   out_2907353862481718620[212] = 0;
   out_2907353862481718620[213] = 0;
   out_2907353862481718620[214] = 0;
   out_2907353862481718620[215] = 0;
   out_2907353862481718620[216] = 0;
   out_2907353862481718620[217] = 0;
   out_2907353862481718620[218] = 0;
   out_2907353862481718620[219] = 0;
   out_2907353862481718620[220] = 0;
   out_2907353862481718620[221] = 0;
   out_2907353862481718620[222] = 0;
   out_2907353862481718620[223] = 0;
   out_2907353862481718620[224] = 0;
   out_2907353862481718620[225] = 0;
   out_2907353862481718620[226] = 0;
   out_2907353862481718620[227] = 0;
   out_2907353862481718620[228] = 1;
   out_2907353862481718620[229] = 0;
   out_2907353862481718620[230] = 0;
   out_2907353862481718620[231] = 0;
   out_2907353862481718620[232] = 0;
   out_2907353862481718620[233] = 0;
   out_2907353862481718620[234] = 0;
   out_2907353862481718620[235] = 0;
   out_2907353862481718620[236] = 0;
   out_2907353862481718620[237] = 0;
   out_2907353862481718620[238] = 0;
   out_2907353862481718620[239] = 0;
   out_2907353862481718620[240] = 0;
   out_2907353862481718620[241] = 0;
   out_2907353862481718620[242] = 0;
   out_2907353862481718620[243] = 0;
   out_2907353862481718620[244] = 0;
   out_2907353862481718620[245] = 0;
   out_2907353862481718620[246] = 0;
   out_2907353862481718620[247] = 1;
   out_2907353862481718620[248] = 0;
   out_2907353862481718620[249] = 0;
   out_2907353862481718620[250] = 0;
   out_2907353862481718620[251] = 0;
   out_2907353862481718620[252] = 0;
   out_2907353862481718620[253] = 0;
   out_2907353862481718620[254] = 0;
   out_2907353862481718620[255] = 0;
   out_2907353862481718620[256] = 0;
   out_2907353862481718620[257] = 0;
   out_2907353862481718620[258] = 0;
   out_2907353862481718620[259] = 0;
   out_2907353862481718620[260] = 0;
   out_2907353862481718620[261] = 0;
   out_2907353862481718620[262] = 0;
   out_2907353862481718620[263] = 0;
   out_2907353862481718620[264] = 0;
   out_2907353862481718620[265] = 0;
   out_2907353862481718620[266] = 1;
   out_2907353862481718620[267] = 0;
   out_2907353862481718620[268] = 0;
   out_2907353862481718620[269] = 0;
   out_2907353862481718620[270] = 0;
   out_2907353862481718620[271] = 0;
   out_2907353862481718620[272] = 0;
   out_2907353862481718620[273] = 0;
   out_2907353862481718620[274] = 0;
   out_2907353862481718620[275] = 0;
   out_2907353862481718620[276] = 0;
   out_2907353862481718620[277] = 0;
   out_2907353862481718620[278] = 0;
   out_2907353862481718620[279] = 0;
   out_2907353862481718620[280] = 0;
   out_2907353862481718620[281] = 0;
   out_2907353862481718620[282] = 0;
   out_2907353862481718620[283] = 0;
   out_2907353862481718620[284] = 0;
   out_2907353862481718620[285] = 1;
   out_2907353862481718620[286] = 0;
   out_2907353862481718620[287] = 0;
   out_2907353862481718620[288] = 0;
   out_2907353862481718620[289] = 0;
   out_2907353862481718620[290] = 0;
   out_2907353862481718620[291] = 0;
   out_2907353862481718620[292] = 0;
   out_2907353862481718620[293] = 0;
   out_2907353862481718620[294] = 0;
   out_2907353862481718620[295] = 0;
   out_2907353862481718620[296] = 0;
   out_2907353862481718620[297] = 0;
   out_2907353862481718620[298] = 0;
   out_2907353862481718620[299] = 0;
   out_2907353862481718620[300] = 0;
   out_2907353862481718620[301] = 0;
   out_2907353862481718620[302] = 0;
   out_2907353862481718620[303] = 0;
   out_2907353862481718620[304] = 1;
   out_2907353862481718620[305] = 0;
   out_2907353862481718620[306] = 0;
   out_2907353862481718620[307] = 0;
   out_2907353862481718620[308] = 0;
   out_2907353862481718620[309] = 0;
   out_2907353862481718620[310] = 0;
   out_2907353862481718620[311] = 0;
   out_2907353862481718620[312] = 0;
   out_2907353862481718620[313] = 0;
   out_2907353862481718620[314] = 0;
   out_2907353862481718620[315] = 0;
   out_2907353862481718620[316] = 0;
   out_2907353862481718620[317] = 0;
   out_2907353862481718620[318] = 0;
   out_2907353862481718620[319] = 0;
   out_2907353862481718620[320] = 0;
   out_2907353862481718620[321] = 0;
   out_2907353862481718620[322] = 0;
   out_2907353862481718620[323] = 1;
}
void h_4(double *state, double *unused, double *out_5762164893197991215) {
   out_5762164893197991215[0] = state[6] + state[9];
   out_5762164893197991215[1] = state[7] + state[10];
   out_5762164893197991215[2] = state[8] + state[11];
}
void H_4(double *state, double *unused, double *out_1991559098167982101) {
   out_1991559098167982101[0] = 0;
   out_1991559098167982101[1] = 0;
   out_1991559098167982101[2] = 0;
   out_1991559098167982101[3] = 0;
   out_1991559098167982101[4] = 0;
   out_1991559098167982101[5] = 0;
   out_1991559098167982101[6] = 1;
   out_1991559098167982101[7] = 0;
   out_1991559098167982101[8] = 0;
   out_1991559098167982101[9] = 1;
   out_1991559098167982101[10] = 0;
   out_1991559098167982101[11] = 0;
   out_1991559098167982101[12] = 0;
   out_1991559098167982101[13] = 0;
   out_1991559098167982101[14] = 0;
   out_1991559098167982101[15] = 0;
   out_1991559098167982101[16] = 0;
   out_1991559098167982101[17] = 0;
   out_1991559098167982101[18] = 0;
   out_1991559098167982101[19] = 0;
   out_1991559098167982101[20] = 0;
   out_1991559098167982101[21] = 0;
   out_1991559098167982101[22] = 0;
   out_1991559098167982101[23] = 0;
   out_1991559098167982101[24] = 0;
   out_1991559098167982101[25] = 1;
   out_1991559098167982101[26] = 0;
   out_1991559098167982101[27] = 0;
   out_1991559098167982101[28] = 1;
   out_1991559098167982101[29] = 0;
   out_1991559098167982101[30] = 0;
   out_1991559098167982101[31] = 0;
   out_1991559098167982101[32] = 0;
   out_1991559098167982101[33] = 0;
   out_1991559098167982101[34] = 0;
   out_1991559098167982101[35] = 0;
   out_1991559098167982101[36] = 0;
   out_1991559098167982101[37] = 0;
   out_1991559098167982101[38] = 0;
   out_1991559098167982101[39] = 0;
   out_1991559098167982101[40] = 0;
   out_1991559098167982101[41] = 0;
   out_1991559098167982101[42] = 0;
   out_1991559098167982101[43] = 0;
   out_1991559098167982101[44] = 1;
   out_1991559098167982101[45] = 0;
   out_1991559098167982101[46] = 0;
   out_1991559098167982101[47] = 1;
   out_1991559098167982101[48] = 0;
   out_1991559098167982101[49] = 0;
   out_1991559098167982101[50] = 0;
   out_1991559098167982101[51] = 0;
   out_1991559098167982101[52] = 0;
   out_1991559098167982101[53] = 0;
}
void h_10(double *state, double *unused, double *out_3329497962186355200) {
   out_3329497962186355200[0] = 9.8100000000000005*sin(state[1]) - state[4]*state[8] + state[5]*state[7] + state[12] + state[15];
   out_3329497962186355200[1] = -9.8100000000000005*sin(state[0])*cos(state[1]) + state[3]*state[8] - state[5]*state[6] + state[13] + state[16];
   out_3329497962186355200[2] = -9.8100000000000005*cos(state[0])*cos(state[1]) - state[3]*state[7] + state[4]*state[6] + state[14] + state[17];
}
void H_10(double *state, double *unused, double *out_5240744345197326249) {
   out_5240744345197326249[0] = 0;
   out_5240744345197326249[1] = 9.8100000000000005*cos(state[1]);
   out_5240744345197326249[2] = 0;
   out_5240744345197326249[3] = 0;
   out_5240744345197326249[4] = -state[8];
   out_5240744345197326249[5] = state[7];
   out_5240744345197326249[6] = 0;
   out_5240744345197326249[7] = state[5];
   out_5240744345197326249[8] = -state[4];
   out_5240744345197326249[9] = 0;
   out_5240744345197326249[10] = 0;
   out_5240744345197326249[11] = 0;
   out_5240744345197326249[12] = 1;
   out_5240744345197326249[13] = 0;
   out_5240744345197326249[14] = 0;
   out_5240744345197326249[15] = 1;
   out_5240744345197326249[16] = 0;
   out_5240744345197326249[17] = 0;
   out_5240744345197326249[18] = -9.8100000000000005*cos(state[0])*cos(state[1]);
   out_5240744345197326249[19] = 9.8100000000000005*sin(state[0])*sin(state[1]);
   out_5240744345197326249[20] = 0;
   out_5240744345197326249[21] = state[8];
   out_5240744345197326249[22] = 0;
   out_5240744345197326249[23] = -state[6];
   out_5240744345197326249[24] = -state[5];
   out_5240744345197326249[25] = 0;
   out_5240744345197326249[26] = state[3];
   out_5240744345197326249[27] = 0;
   out_5240744345197326249[28] = 0;
   out_5240744345197326249[29] = 0;
   out_5240744345197326249[30] = 0;
   out_5240744345197326249[31] = 1;
   out_5240744345197326249[32] = 0;
   out_5240744345197326249[33] = 0;
   out_5240744345197326249[34] = 1;
   out_5240744345197326249[35] = 0;
   out_5240744345197326249[36] = 9.8100000000000005*sin(state[0])*cos(state[1]);
   out_5240744345197326249[37] = 9.8100000000000005*sin(state[1])*cos(state[0]);
   out_5240744345197326249[38] = 0;
   out_5240744345197326249[39] = -state[7];
   out_5240744345197326249[40] = state[6];
   out_5240744345197326249[41] = 0;
   out_5240744345197326249[42] = state[4];
   out_5240744345197326249[43] = -state[3];
   out_5240744345197326249[44] = 0;
   out_5240744345197326249[45] = 0;
   out_5240744345197326249[46] = 0;
   out_5240744345197326249[47] = 0;
   out_5240744345197326249[48] = 0;
   out_5240744345197326249[49] = 0;
   out_5240744345197326249[50] = 1;
   out_5240744345197326249[51] = 0;
   out_5240744345197326249[52] = 0;
   out_5240744345197326249[53] = 1;
}
void h_13(double *state, double *unused, double *out_1522921738805939979) {
   out_1522921738805939979[0] = state[3];
   out_1522921738805939979[1] = state[4];
   out_1522921738805939979[2] = state[5];
}
void H_13(double *state, double *unused, double *out_1220714727164350700) {
   out_1220714727164350700[0] = 0;
   out_1220714727164350700[1] = 0;
   out_1220714727164350700[2] = 0;
   out_1220714727164350700[3] = 1;
   out_1220714727164350700[4] = 0;
   out_1220714727164350700[5] = 0;
   out_1220714727164350700[6] = 0;
   out_1220714727164350700[7] = 0;
   out_1220714727164350700[8] = 0;
   out_1220714727164350700[9] = 0;
   out_1220714727164350700[10] = 0;
   out_1220714727164350700[11] = 0;
   out_1220714727164350700[12] = 0;
   out_1220714727164350700[13] = 0;
   out_1220714727164350700[14] = 0;
   out_1220714727164350700[15] = 0;
   out_1220714727164350700[16] = 0;
   out_1220714727164350700[17] = 0;
   out_1220714727164350700[18] = 0;
   out_1220714727164350700[19] = 0;
   out_1220714727164350700[20] = 0;
   out_1220714727164350700[21] = 0;
   out_1220714727164350700[22] = 1;
   out_1220714727164350700[23] = 0;
   out_1220714727164350700[24] = 0;
   out_1220714727164350700[25] = 0;
   out_1220714727164350700[26] = 0;
   out_1220714727164350700[27] = 0;
   out_1220714727164350700[28] = 0;
   out_1220714727164350700[29] = 0;
   out_1220714727164350700[30] = 0;
   out_1220714727164350700[31] = 0;
   out_1220714727164350700[32] = 0;
   out_1220714727164350700[33] = 0;
   out_1220714727164350700[34] = 0;
   out_1220714727164350700[35] = 0;
   out_1220714727164350700[36] = 0;
   out_1220714727164350700[37] = 0;
   out_1220714727164350700[38] = 0;
   out_1220714727164350700[39] = 0;
   out_1220714727164350700[40] = 0;
   out_1220714727164350700[41] = 1;
   out_1220714727164350700[42] = 0;
   out_1220714727164350700[43] = 0;
   out_1220714727164350700[44] = 0;
   out_1220714727164350700[45] = 0;
   out_1220714727164350700[46] = 0;
   out_1220714727164350700[47] = 0;
   out_1220714727164350700[48] = 0;
   out_1220714727164350700[49] = 0;
   out_1220714727164350700[50] = 0;
   out_1220714727164350700[51] = 0;
   out_1220714727164350700[52] = 0;
   out_1220714727164350700[53] = 0;
}
void h_14(double *state, double *unused, double *out_8671268420975878781) {
   out_8671268420975878781[0] = state[6];
   out_8671268420975878781[1] = state[7];
   out_8671268420975878781[2] = state[8];
}
void H_14(double *state, double *unused, double *out_1971681758171502428) {
   out_1971681758171502428[0] = 0;
   out_1971681758171502428[1] = 0;
   out_1971681758171502428[2] = 0;
   out_1971681758171502428[3] = 0;
   out_1971681758171502428[4] = 0;
   out_1971681758171502428[5] = 0;
   out_1971681758171502428[6] = 1;
   out_1971681758171502428[7] = 0;
   out_1971681758171502428[8] = 0;
   out_1971681758171502428[9] = 0;
   out_1971681758171502428[10] = 0;
   out_1971681758171502428[11] = 0;
   out_1971681758171502428[12] = 0;
   out_1971681758171502428[13] = 0;
   out_1971681758171502428[14] = 0;
   out_1971681758171502428[15] = 0;
   out_1971681758171502428[16] = 0;
   out_1971681758171502428[17] = 0;
   out_1971681758171502428[18] = 0;
   out_1971681758171502428[19] = 0;
   out_1971681758171502428[20] = 0;
   out_1971681758171502428[21] = 0;
   out_1971681758171502428[22] = 0;
   out_1971681758171502428[23] = 0;
   out_1971681758171502428[24] = 0;
   out_1971681758171502428[25] = 1;
   out_1971681758171502428[26] = 0;
   out_1971681758171502428[27] = 0;
   out_1971681758171502428[28] = 0;
   out_1971681758171502428[29] = 0;
   out_1971681758171502428[30] = 0;
   out_1971681758171502428[31] = 0;
   out_1971681758171502428[32] = 0;
   out_1971681758171502428[33] = 0;
   out_1971681758171502428[34] = 0;
   out_1971681758171502428[35] = 0;
   out_1971681758171502428[36] = 0;
   out_1971681758171502428[37] = 0;
   out_1971681758171502428[38] = 0;
   out_1971681758171502428[39] = 0;
   out_1971681758171502428[40] = 0;
   out_1971681758171502428[41] = 0;
   out_1971681758171502428[42] = 0;
   out_1971681758171502428[43] = 0;
   out_1971681758171502428[44] = 1;
   out_1971681758171502428[45] = 0;
   out_1971681758171502428[46] = 0;
   out_1971681758171502428[47] = 0;
   out_1971681758171502428[48] = 0;
   out_1971681758171502428[49] = 0;
   out_1971681758171502428[50] = 0;
   out_1971681758171502428[51] = 0;
   out_1971681758171502428[52] = 0;
   out_1971681758171502428[53] = 0;
}
#include <eigen3/Eigen/Dense>
#include <iostream>

typedef Eigen::Matrix<double, DIM, DIM, Eigen::RowMajor> DDM;
typedef Eigen::Matrix<double, EDIM, EDIM, Eigen::RowMajor> EEM;
typedef Eigen::Matrix<double, DIM, EDIM, Eigen::RowMajor> DEM;

void predict(double *in_x, double *in_P, double *in_Q, double dt) {
  typedef Eigen::Matrix<double, MEDIM, MEDIM, Eigen::RowMajor> RRM;

  double nx[DIM] = {0};
  double in_F[EDIM*EDIM] = {0};

  // functions from sympy
  f_fun(in_x, dt, nx);
  F_fun(in_x, dt, in_F);


  EEM F(in_F);
  EEM P(in_P);
  EEM Q(in_Q);

  RRM F_main = F.topLeftCorner(MEDIM, MEDIM);
  P.topLeftCorner(MEDIM, MEDIM) = (F_main * P.topLeftCorner(MEDIM, MEDIM)) * F_main.transpose();
  P.topRightCorner(MEDIM, EDIM - MEDIM) = F_main * P.topRightCorner(MEDIM, EDIM - MEDIM);
  P.bottomLeftCorner(EDIM - MEDIM, MEDIM) = P.bottomLeftCorner(EDIM - MEDIM, MEDIM) * F_main.transpose();

  P = P + dt*Q;

  // copy out state
  memcpy(in_x, nx, DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
}

// note: extra_args dim only correct when null space projecting
// otherwise 1
template <int ZDIM, int EADIM, bool MAHA_TEST>
void update(double *in_x, double *in_P, Hfun h_fun, Hfun H_fun, Hfun Hea_fun, double *in_z, double *in_R, double *in_ea, double MAHA_THRESHOLD) {
  typedef Eigen::Matrix<double, ZDIM, ZDIM, Eigen::RowMajor> ZZM;
  typedef Eigen::Matrix<double, ZDIM, DIM, Eigen::RowMajor> ZDM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, EDIM, Eigen::RowMajor> XEM;
  //typedef Eigen::Matrix<double, EDIM, ZDIM, Eigen::RowMajor> EZM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, 1> X1M;
  typedef Eigen::Matrix<double, Eigen::Dynamic, Eigen::Dynamic, Eigen::RowMajor> XXM;

  double in_hx[ZDIM] = {0};
  double in_H[ZDIM * DIM] = {0};
  double in_H_mod[EDIM * DIM] = {0};
  double delta_x[EDIM] = {0};
  double x_new[DIM] = {0};


  // state x, P
  Eigen::Matrix<double, ZDIM, 1> z(in_z);
  EEM P(in_P);
  ZZM pre_R(in_R);

  // functions from sympy
  h_fun(in_x, in_ea, in_hx);
  H_fun(in_x, in_ea, in_H);
  ZDM pre_H(in_H);

  // get y (y = z - hx)
  Eigen::Matrix<double, ZDIM, 1> pre_y(in_hx); pre_y = z - pre_y;
  X1M y; XXM H; XXM R;
  if (Hea_fun){
    typedef Eigen::Matrix<double, ZDIM, EADIM, Eigen::RowMajor> ZAM;
    double in_Hea[ZDIM * EADIM] = {0};
    Hea_fun(in_x, in_ea, in_Hea);
    ZAM Hea(in_Hea);
    XXM A = Hea.transpose().fullPivLu().kernel();


    y = A.transpose() * pre_y;
    H = A.transpose() * pre_H;
    R = A.transpose() * pre_R * A;
  } else {
    y = pre_y;
    H = pre_H;
    R = pre_R;
  }
  // get modified H
  H_mod_fun(in_x, in_H_mod);
  DEM H_mod(in_H_mod);
  XEM H_err = H * H_mod;

  // Do mahalobis distance test
  if (MAHA_TEST){
    XXM a = (H_err * P * H_err.transpose() + R).inverse();
    double maha_dist = y.transpose() * a * y;
    if (maha_dist > MAHA_THRESHOLD){
      R = 1.0e16 * R;
    }
  }

  // Outlier resilient weighting
  double weight = 1;//(1.5)/(1 + y.squaredNorm()/R.sum());

  // kalman gains and I_KH
  XXM S = ((H_err * P) * H_err.transpose()) + R/weight;
  XEM KT = S.fullPivLu().solve(H_err * P.transpose());
  //EZM K = KT.transpose(); TODO: WHY DOES THIS NOT COMPILE?
  //EZM K = S.fullPivLu().solve(H_err * P.transpose()).transpose();
  //std::cout << "Here is the matrix rot:\n" << K << std::endl;
  EEM I_KH = Eigen::Matrix<double, EDIM, EDIM>::Identity() - (KT.transpose() * H_err);

  // update state by injecting dx
  Eigen::Matrix<double, EDIM, 1> dx(delta_x);
  dx  = (KT.transpose() * y);
  memcpy(delta_x, dx.data(), EDIM * sizeof(double));
  err_fun(in_x, delta_x, x_new);
  Eigen::Matrix<double, DIM, 1> x(x_new);

  // update cov
  P = ((I_KH * P) * I_KH.transpose()) + ((KT.transpose() * R) * KT);

  // copy out state
  memcpy(in_x, x.data(), DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
  memcpy(in_z, y.data(), y.rows() * sizeof(double));
}




}
extern "C" {

void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_4, H_4, NULL, in_z, in_R, in_ea, MAHA_THRESH_4);
}
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_10, H_10, NULL, in_z, in_R, in_ea, MAHA_THRESH_10);
}
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_13, H_13, NULL, in_z, in_R, in_ea, MAHA_THRESH_13);
}
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_14, H_14, NULL, in_z, in_R, in_ea, MAHA_THRESH_14);
}
void pose_err_fun(double *nom_x, double *delta_x, double *out_3166350878133105159) {
  err_fun(nom_x, delta_x, out_3166350878133105159);
}
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_6765328247498387746) {
  inv_err_fun(nom_x, true_x, out_6765328247498387746);
}
void pose_H_mod_fun(double *state, double *out_2745720100222694708) {
  H_mod_fun(state, out_2745720100222694708);
}
void pose_f_fun(double *state, double dt, double *out_8254528685838972398) {
  f_fun(state,  dt, out_8254528685838972398);
}
void pose_F_fun(double *state, double dt, double *out_2907353862481718620) {
  F_fun(state,  dt, out_2907353862481718620);
}
void pose_h_4(double *state, double *unused, double *out_5762164893197991215) {
  h_4(state, unused, out_5762164893197991215);
}
void pose_H_4(double *state, double *unused, double *out_1991559098167982101) {
  H_4(state, unused, out_1991559098167982101);
}
void pose_h_10(double *state, double *unused, double *out_3329497962186355200) {
  h_10(state, unused, out_3329497962186355200);
}
void pose_H_10(double *state, double *unused, double *out_5240744345197326249) {
  H_10(state, unused, out_5240744345197326249);
}
void pose_h_13(double *state, double *unused, double *out_1522921738805939979) {
  h_13(state, unused, out_1522921738805939979);
}
void pose_H_13(double *state, double *unused, double *out_1220714727164350700) {
  H_13(state, unused, out_1220714727164350700);
}
void pose_h_14(double *state, double *unused, double *out_8671268420975878781) {
  h_14(state, unused, out_8671268420975878781);
}
void pose_H_14(double *state, double *unused, double *out_1971681758171502428) {
  H_14(state, unused, out_1971681758171502428);
}
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
}
}

const EKF pose = {
  .name = "pose",
  .kinds = { 4, 10, 13, 14 },
  .feature_kinds = {  },
  .f_fun = pose_f_fun,
  .F_fun = pose_F_fun,
  .err_fun = pose_err_fun,
  .inv_err_fun = pose_inv_err_fun,
  .H_mod_fun = pose_H_mod_fun,
  .predict = pose_predict,
  .hs = {
    { 4, pose_h_4 },
    { 10, pose_h_10 },
    { 13, pose_h_13 },
    { 14, pose_h_14 },
  },
  .Hs = {
    { 4, pose_H_4 },
    { 10, pose_H_10 },
    { 13, pose_H_13 },
    { 14, pose_H_14 },
  },
  .updates = {
    { 4, pose_update_4 },
    { 10, pose_update_10 },
    { 13, pose_update_13 },
    { 14, pose_update_14 },
  },
  .Hes = {
  },
  .sets = {
  },
  .extra_routines = {
  },
};

ekf_lib_init(pose)
