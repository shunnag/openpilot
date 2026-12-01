#include "car.h"

namespace {
#define DIM 9
#define EDIM 9
#define MEDIM 9
typedef void (*Hfun)(double *, double *, double *);

double rotational_inertia;

void set_rotational_inertia(double x){ rotational_inertia = x;}

double center_to_front;

void set_center_to_front(double x){ center_to_front = x;}

double center_to_rear;

void set_center_to_rear(double x){ center_to_rear = x;}

double stiffness_front;

void set_stiffness_front(double x){ stiffness_front = x;}

double stiffness_rear;

void set_stiffness_rear(double x){ stiffness_rear = x;}
const static double MAHA_THRESH_25 = 3.8414588206941227;
const static double MAHA_THRESH_24 = 5.991464547107981;
const static double MAHA_THRESH_30 = 3.8414588206941227;
const static double MAHA_THRESH_26 = 3.8414588206941227;
const static double MAHA_THRESH_27 = 3.8414588206941227;
const static double MAHA_THRESH_29 = 3.8414588206941227;
const static double MAHA_THRESH_28 = 3.8414588206941227;
const static double MAHA_THRESH_31 = 3.8414588206941227;

/******************************************************************************
 *                      Code generated with SymPy 1.14.0                      *
 *                                                                            *
 *              See http://www.sympy.org/ for more information.               *
 *                                                                            *
 *                         This file is part of 'ekf'                         *
 ******************************************************************************/
void err_fun(double *nom_x, double *delta_x, double *out_2642223512286474402) {
   out_2642223512286474402[0] = delta_x[0] + nom_x[0];
   out_2642223512286474402[1] = delta_x[1] + nom_x[1];
   out_2642223512286474402[2] = delta_x[2] + nom_x[2];
   out_2642223512286474402[3] = delta_x[3] + nom_x[3];
   out_2642223512286474402[4] = delta_x[4] + nom_x[4];
   out_2642223512286474402[5] = delta_x[5] + nom_x[5];
   out_2642223512286474402[6] = delta_x[6] + nom_x[6];
   out_2642223512286474402[7] = delta_x[7] + nom_x[7];
   out_2642223512286474402[8] = delta_x[8] + nom_x[8];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_5965036917034109146) {
   out_5965036917034109146[0] = -nom_x[0] + true_x[0];
   out_5965036917034109146[1] = -nom_x[1] + true_x[1];
   out_5965036917034109146[2] = -nom_x[2] + true_x[2];
   out_5965036917034109146[3] = -nom_x[3] + true_x[3];
   out_5965036917034109146[4] = -nom_x[4] + true_x[4];
   out_5965036917034109146[5] = -nom_x[5] + true_x[5];
   out_5965036917034109146[6] = -nom_x[6] + true_x[6];
   out_5965036917034109146[7] = -nom_x[7] + true_x[7];
   out_5965036917034109146[8] = -nom_x[8] + true_x[8];
}
void H_mod_fun(double *state, double *out_2783139031484439289) {
   out_2783139031484439289[0] = 1.0;
   out_2783139031484439289[1] = 0.0;
   out_2783139031484439289[2] = 0.0;
   out_2783139031484439289[3] = 0.0;
   out_2783139031484439289[4] = 0.0;
   out_2783139031484439289[5] = 0.0;
   out_2783139031484439289[6] = 0.0;
   out_2783139031484439289[7] = 0.0;
   out_2783139031484439289[8] = 0.0;
   out_2783139031484439289[9] = 0.0;
   out_2783139031484439289[10] = 1.0;
   out_2783139031484439289[11] = 0.0;
   out_2783139031484439289[12] = 0.0;
   out_2783139031484439289[13] = 0.0;
   out_2783139031484439289[14] = 0.0;
   out_2783139031484439289[15] = 0.0;
   out_2783139031484439289[16] = 0.0;
   out_2783139031484439289[17] = 0.0;
   out_2783139031484439289[18] = 0.0;
   out_2783139031484439289[19] = 0.0;
   out_2783139031484439289[20] = 1.0;
   out_2783139031484439289[21] = 0.0;
   out_2783139031484439289[22] = 0.0;
   out_2783139031484439289[23] = 0.0;
   out_2783139031484439289[24] = 0.0;
   out_2783139031484439289[25] = 0.0;
   out_2783139031484439289[26] = 0.0;
   out_2783139031484439289[27] = 0.0;
   out_2783139031484439289[28] = 0.0;
   out_2783139031484439289[29] = 0.0;
   out_2783139031484439289[30] = 1.0;
   out_2783139031484439289[31] = 0.0;
   out_2783139031484439289[32] = 0.0;
   out_2783139031484439289[33] = 0.0;
   out_2783139031484439289[34] = 0.0;
   out_2783139031484439289[35] = 0.0;
   out_2783139031484439289[36] = 0.0;
   out_2783139031484439289[37] = 0.0;
   out_2783139031484439289[38] = 0.0;
   out_2783139031484439289[39] = 0.0;
   out_2783139031484439289[40] = 1.0;
   out_2783139031484439289[41] = 0.0;
   out_2783139031484439289[42] = 0.0;
   out_2783139031484439289[43] = 0.0;
   out_2783139031484439289[44] = 0.0;
   out_2783139031484439289[45] = 0.0;
   out_2783139031484439289[46] = 0.0;
   out_2783139031484439289[47] = 0.0;
   out_2783139031484439289[48] = 0.0;
   out_2783139031484439289[49] = 0.0;
   out_2783139031484439289[50] = 1.0;
   out_2783139031484439289[51] = 0.0;
   out_2783139031484439289[52] = 0.0;
   out_2783139031484439289[53] = 0.0;
   out_2783139031484439289[54] = 0.0;
   out_2783139031484439289[55] = 0.0;
   out_2783139031484439289[56] = 0.0;
   out_2783139031484439289[57] = 0.0;
   out_2783139031484439289[58] = 0.0;
   out_2783139031484439289[59] = 0.0;
   out_2783139031484439289[60] = 1.0;
   out_2783139031484439289[61] = 0.0;
   out_2783139031484439289[62] = 0.0;
   out_2783139031484439289[63] = 0.0;
   out_2783139031484439289[64] = 0.0;
   out_2783139031484439289[65] = 0.0;
   out_2783139031484439289[66] = 0.0;
   out_2783139031484439289[67] = 0.0;
   out_2783139031484439289[68] = 0.0;
   out_2783139031484439289[69] = 0.0;
   out_2783139031484439289[70] = 1.0;
   out_2783139031484439289[71] = 0.0;
   out_2783139031484439289[72] = 0.0;
   out_2783139031484439289[73] = 0.0;
   out_2783139031484439289[74] = 0.0;
   out_2783139031484439289[75] = 0.0;
   out_2783139031484439289[76] = 0.0;
   out_2783139031484439289[77] = 0.0;
   out_2783139031484439289[78] = 0.0;
   out_2783139031484439289[79] = 0.0;
   out_2783139031484439289[80] = 1.0;
}
void f_fun(double *state, double dt, double *out_4597112155130649564) {
   out_4597112155130649564[0] = state[0];
   out_4597112155130649564[1] = state[1];
   out_4597112155130649564[2] = state[2];
   out_4597112155130649564[3] = state[3];
   out_4597112155130649564[4] = state[4];
   out_4597112155130649564[5] = dt*(stiffness_front*(-state[2] - state[3] + state[7])*state[0]/state[1] + (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/state[4] + ((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4])*state[6] - 9.8100000000000005*state[8]) + state[5];
   out_4597112155130649564[6] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*state[4])) + state[6];
   out_4597112155130649564[7] = state[7];
   out_4597112155130649564[8] = state[8];
}
void F_fun(double *state, double dt, double *out_7932003259043875896) {
   out_7932003259043875896[0] = 1;
   out_7932003259043875896[1] = 0;
   out_7932003259043875896[2] = 0;
   out_7932003259043875896[3] = 0;
   out_7932003259043875896[4] = 0;
   out_7932003259043875896[5] = 0;
   out_7932003259043875896[6] = 0;
   out_7932003259043875896[7] = 0;
   out_7932003259043875896[8] = 0;
   out_7932003259043875896[9] = 0;
   out_7932003259043875896[10] = 1;
   out_7932003259043875896[11] = 0;
   out_7932003259043875896[12] = 0;
   out_7932003259043875896[13] = 0;
   out_7932003259043875896[14] = 0;
   out_7932003259043875896[15] = 0;
   out_7932003259043875896[16] = 0;
   out_7932003259043875896[17] = 0;
   out_7932003259043875896[18] = 0;
   out_7932003259043875896[19] = 0;
   out_7932003259043875896[20] = 1;
   out_7932003259043875896[21] = 0;
   out_7932003259043875896[22] = 0;
   out_7932003259043875896[23] = 0;
   out_7932003259043875896[24] = 0;
   out_7932003259043875896[25] = 0;
   out_7932003259043875896[26] = 0;
   out_7932003259043875896[27] = 0;
   out_7932003259043875896[28] = 0;
   out_7932003259043875896[29] = 0;
   out_7932003259043875896[30] = 1;
   out_7932003259043875896[31] = 0;
   out_7932003259043875896[32] = 0;
   out_7932003259043875896[33] = 0;
   out_7932003259043875896[34] = 0;
   out_7932003259043875896[35] = 0;
   out_7932003259043875896[36] = 0;
   out_7932003259043875896[37] = 0;
   out_7932003259043875896[38] = 0;
   out_7932003259043875896[39] = 0;
   out_7932003259043875896[40] = 1;
   out_7932003259043875896[41] = 0;
   out_7932003259043875896[42] = 0;
   out_7932003259043875896[43] = 0;
   out_7932003259043875896[44] = 0;
   out_7932003259043875896[45] = dt*(stiffness_front*(-state[2] - state[3] + state[7])/state[1] + (-stiffness_front - stiffness_rear)*state[5]/state[4] + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[6]/state[4]);
   out_7932003259043875896[46] = -dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/pow(state[1], 2);
   out_7932003259043875896[47] = -dt*stiffness_front*state[0]/state[1];
   out_7932003259043875896[48] = -dt*stiffness_front*state[0]/state[1];
   out_7932003259043875896[49] = dt*(-(-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/pow(state[4], 2) + (-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/pow(state[4], 2) - 1)*state[6]);
   out_7932003259043875896[50] = dt*(-stiffness_front*state[0] - stiffness_rear*state[0])/state[4] + 1;
   out_7932003259043875896[51] = dt*((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4]);
   out_7932003259043875896[52] = dt*stiffness_front*state[0]/state[1];
   out_7932003259043875896[53] = -9.8100000000000005*dt;
   out_7932003259043875896[54] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front - pow(center_to_rear, 2)*stiffness_rear)*state[6]/(rotational_inertia*state[4]));
   out_7932003259043875896[55] = -center_to_front*dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*pow(state[1], 2));
   out_7932003259043875896[56] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_7932003259043875896[57] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_7932003259043875896[58] = dt*(-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*pow(state[4], 2)) - (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*pow(state[4], 2)));
   out_7932003259043875896[59] = dt*(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(rotational_inertia*state[4]);
   out_7932003259043875896[60] = dt*(-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])/(rotational_inertia*state[4]) + 1;
   out_7932003259043875896[61] = center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_7932003259043875896[62] = 0;
   out_7932003259043875896[63] = 0;
   out_7932003259043875896[64] = 0;
   out_7932003259043875896[65] = 0;
   out_7932003259043875896[66] = 0;
   out_7932003259043875896[67] = 0;
   out_7932003259043875896[68] = 0;
   out_7932003259043875896[69] = 0;
   out_7932003259043875896[70] = 1;
   out_7932003259043875896[71] = 0;
   out_7932003259043875896[72] = 0;
   out_7932003259043875896[73] = 0;
   out_7932003259043875896[74] = 0;
   out_7932003259043875896[75] = 0;
   out_7932003259043875896[76] = 0;
   out_7932003259043875896[77] = 0;
   out_7932003259043875896[78] = 0;
   out_7932003259043875896[79] = 0;
   out_7932003259043875896[80] = 1;
}
void h_25(double *state, double *unused, double *out_1900786877050063003) {
   out_1900786877050063003[0] = state[6];
}
void H_25(double *state, double *unused, double *out_739841618505052388) {
   out_739841618505052388[0] = 0;
   out_739841618505052388[1] = 0;
   out_739841618505052388[2] = 0;
   out_739841618505052388[3] = 0;
   out_739841618505052388[4] = 0;
   out_739841618505052388[5] = 0;
   out_739841618505052388[6] = 1;
   out_739841618505052388[7] = 0;
   out_739841618505052388[8] = 0;
}
void h_24(double *state, double *unused, double *out_1170704283035597041) {
   out_1170704283035597041[0] = state[4];
   out_1170704283035597041[1] = state[5];
}
void H_24(double *state, double *unused, double *out_4006667708461456646) {
   out_4006667708461456646[0] = 0;
   out_4006667708461456646[1] = 0;
   out_4006667708461456646[2] = 0;
   out_4006667708461456646[3] = 0;
   out_4006667708461456646[4] = 1;
   out_4006667708461456646[5] = 0;
   out_4006667708461456646[6] = 0;
   out_4006667708461456646[7] = 0;
   out_4006667708461456646[8] = 0;
   out_4006667708461456646[9] = 0;
   out_4006667708461456646[10] = 0;
   out_4006667708461456646[11] = 0;
   out_4006667708461456646[12] = 0;
   out_4006667708461456646[13] = 0;
   out_4006667708461456646[14] = 1;
   out_4006667708461456646[15] = 0;
   out_4006667708461456646[16] = 0;
   out_4006667708461456646[17] = 0;
}
void h_30(double *state, double *unused, double *out_5559771887198825322) {
   out_5559771887198825322[0] = state[4];
}
void H_30(double *state, double *unused, double *out_7656531959996669143) {
   out_7656531959996669143[0] = 0;
   out_7656531959996669143[1] = 0;
   out_7656531959996669143[2] = 0;
   out_7656531959996669143[3] = 0;
   out_7656531959996669143[4] = 1;
   out_7656531959996669143[5] = 0;
   out_7656531959996669143[6] = 0;
   out_7656531959996669143[7] = 0;
   out_7656531959996669143[8] = 0;
}
void h_26(double *state, double *unused, double *out_7885298918849880649) {
   out_7885298918849880649[0] = state[7];
}
void H_26(double *state, double *unused, double *out_3001661700369003836) {
   out_3001661700369003836[0] = 0;
   out_3001661700369003836[1] = 0;
   out_3001661700369003836[2] = 0;
   out_3001661700369003836[3] = 0;
   out_3001661700369003836[4] = 0;
   out_3001661700369003836[5] = 0;
   out_3001661700369003836[6] = 0;
   out_3001661700369003836[7] = 1;
   out_3001661700369003836[8] = 0;
}
void h_27(double *state, double *unused, double *out_479384495584155346) {
   out_479384495584155346[0] = state[3];
}
void H_27(double *state, double *unused, double *out_5481768648196244232) {
   out_5481768648196244232[0] = 0;
   out_5481768648196244232[1] = 0;
   out_5481768648196244232[2] = 0;
   out_5481768648196244232[3] = 1;
   out_5481768648196244232[4] = 0;
   out_5481768648196244232[5] = 0;
   out_5481768648196244232[6] = 0;
   out_5481768648196244232[7] = 0;
   out_5481768648196244232[8] = 0;
}
void h_29(double *state, double *unused, double *out_6229675880309657761) {
   out_6229675880309657761[0] = state[1];
}
void H_29(double *state, double *unused, double *out_8166763304311061327) {
   out_8166763304311061327[0] = 0;
   out_8166763304311061327[1] = 1;
   out_8166763304311061327[2] = 0;
   out_8166763304311061327[3] = 0;
   out_8166763304311061327[4] = 0;
   out_8166763304311061327[5] = 0;
   out_8166763304311061327[6] = 0;
   out_8166763304311061327[7] = 0;
   out_8166763304311061327[8] = 0;
}
void h_28(double *state, double *unused, double *out_5441764493265448578) {
   out_5441764493265448578[0] = state[0];
}
void H_28(double *state, double *unused, double *out_1313993095742837375) {
   out_1313993095742837375[0] = 1;
   out_1313993095742837375[1] = 0;
   out_1313993095742837375[2] = 0;
   out_1313993095742837375[3] = 0;
   out_1313993095742837375[4] = 0;
   out_1313993095742837375[5] = 0;
   out_1313993095742837375[6] = 0;
   out_1313993095742837375[7] = 0;
   out_1313993095742837375[8] = 0;
}
void h_31(double *state, double *unused, double *out_2057973545401192148) {
   out_2057973545401192148[0] = state[8];
}
void H_31(double *state, double *unused, double *out_770487580382012816) {
   out_770487580382012816[0] = 0;
   out_770487580382012816[1] = 0;
   out_770487580382012816[2] = 0;
   out_770487580382012816[3] = 0;
   out_770487580382012816[4] = 0;
   out_770487580382012816[5] = 0;
   out_770487580382012816[6] = 0;
   out_770487580382012816[7] = 0;
   out_770487580382012816[8] = 1;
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

void car_update_25(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_25, H_25, NULL, in_z, in_R, in_ea, MAHA_THRESH_25);
}
void car_update_24(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<2, 3, 0>(in_x, in_P, h_24, H_24, NULL, in_z, in_R, in_ea, MAHA_THRESH_24);
}
void car_update_30(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_30, H_30, NULL, in_z, in_R, in_ea, MAHA_THRESH_30);
}
void car_update_26(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_26, H_26, NULL, in_z, in_R, in_ea, MAHA_THRESH_26);
}
void car_update_27(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_27, H_27, NULL, in_z, in_R, in_ea, MAHA_THRESH_27);
}
void car_update_29(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_29, H_29, NULL, in_z, in_R, in_ea, MAHA_THRESH_29);
}
void car_update_28(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_28, H_28, NULL, in_z, in_R, in_ea, MAHA_THRESH_28);
}
void car_update_31(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_31, H_31, NULL, in_z, in_R, in_ea, MAHA_THRESH_31);
}
void car_err_fun(double *nom_x, double *delta_x, double *out_2642223512286474402) {
  err_fun(nom_x, delta_x, out_2642223512286474402);
}
void car_inv_err_fun(double *nom_x, double *true_x, double *out_5965036917034109146) {
  inv_err_fun(nom_x, true_x, out_5965036917034109146);
}
void car_H_mod_fun(double *state, double *out_2783139031484439289) {
  H_mod_fun(state, out_2783139031484439289);
}
void car_f_fun(double *state, double dt, double *out_4597112155130649564) {
  f_fun(state,  dt, out_4597112155130649564);
}
void car_F_fun(double *state, double dt, double *out_7932003259043875896) {
  F_fun(state,  dt, out_7932003259043875896);
}
void car_h_25(double *state, double *unused, double *out_1900786877050063003) {
  h_25(state, unused, out_1900786877050063003);
}
void car_H_25(double *state, double *unused, double *out_739841618505052388) {
  H_25(state, unused, out_739841618505052388);
}
void car_h_24(double *state, double *unused, double *out_1170704283035597041) {
  h_24(state, unused, out_1170704283035597041);
}
void car_H_24(double *state, double *unused, double *out_4006667708461456646) {
  H_24(state, unused, out_4006667708461456646);
}
void car_h_30(double *state, double *unused, double *out_5559771887198825322) {
  h_30(state, unused, out_5559771887198825322);
}
void car_H_30(double *state, double *unused, double *out_7656531959996669143) {
  H_30(state, unused, out_7656531959996669143);
}
void car_h_26(double *state, double *unused, double *out_7885298918849880649) {
  h_26(state, unused, out_7885298918849880649);
}
void car_H_26(double *state, double *unused, double *out_3001661700369003836) {
  H_26(state, unused, out_3001661700369003836);
}
void car_h_27(double *state, double *unused, double *out_479384495584155346) {
  h_27(state, unused, out_479384495584155346);
}
void car_H_27(double *state, double *unused, double *out_5481768648196244232) {
  H_27(state, unused, out_5481768648196244232);
}
void car_h_29(double *state, double *unused, double *out_6229675880309657761) {
  h_29(state, unused, out_6229675880309657761);
}
void car_H_29(double *state, double *unused, double *out_8166763304311061327) {
  H_29(state, unused, out_8166763304311061327);
}
void car_h_28(double *state, double *unused, double *out_5441764493265448578) {
  h_28(state, unused, out_5441764493265448578);
}
void car_H_28(double *state, double *unused, double *out_1313993095742837375) {
  H_28(state, unused, out_1313993095742837375);
}
void car_h_31(double *state, double *unused, double *out_2057973545401192148) {
  h_31(state, unused, out_2057973545401192148);
}
void car_H_31(double *state, double *unused, double *out_770487580382012816) {
  H_31(state, unused, out_770487580382012816);
}
void car_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
}
void car_set_rotational_inertia(double x) {
  set_rotational_inertia(x);
}
void car_set_center_to_front(double x) {
  set_center_to_front(x);
}
void car_set_center_to_rear(double x) {
  set_center_to_rear(x);
}
void car_set_stiffness_front(double x) {
  set_stiffness_front(x);
}
void car_set_stiffness_rear(double x) {
  set_stiffness_rear(x);
}
}

const EKF car = {
  .name = "car",
  .kinds = { 25, 24, 30, 26, 27, 29, 28, 31 },
  .feature_kinds = {  },
  .f_fun = car_f_fun,
  .F_fun = car_F_fun,
  .err_fun = car_err_fun,
  .inv_err_fun = car_inv_err_fun,
  .H_mod_fun = car_H_mod_fun,
  .predict = car_predict,
  .hs = {
    { 25, car_h_25 },
    { 24, car_h_24 },
    { 30, car_h_30 },
    { 26, car_h_26 },
    { 27, car_h_27 },
    { 29, car_h_29 },
    { 28, car_h_28 },
    { 31, car_h_31 },
  },
  .Hs = {
    { 25, car_H_25 },
    { 24, car_H_24 },
    { 30, car_H_30 },
    { 26, car_H_26 },
    { 27, car_H_27 },
    { 29, car_H_29 },
    { 28, car_H_28 },
    { 31, car_H_31 },
  },
  .updates = {
    { 25, car_update_25 },
    { 24, car_update_24 },
    { 30, car_update_30 },
    { 26, car_update_26 },
    { 27, car_update_27 },
    { 29, car_update_29 },
    { 28, car_update_28 },
    { 31, car_update_31 },
  },
  .Hes = {
  },
  .sets = {
    { "rotational_inertia", car_set_rotational_inertia },
    { "center_to_front", car_set_center_to_front },
    { "center_to_rear", car_set_center_to_rear },
    { "stiffness_front", car_set_stiffness_front },
    { "stiffness_rear", car_set_stiffness_rear },
  },
  .extra_routines = {
  },
};

ekf_lib_init(car)
