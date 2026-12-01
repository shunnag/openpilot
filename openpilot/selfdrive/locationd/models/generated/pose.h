#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_err_fun(double *nom_x, double *delta_x, double *out_3166350878133105159);
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_6765328247498387746);
void pose_H_mod_fun(double *state, double *out_2745720100222694708);
void pose_f_fun(double *state, double dt, double *out_8254528685838972398);
void pose_F_fun(double *state, double dt, double *out_2907353862481718620);
void pose_h_4(double *state, double *unused, double *out_5762164893197991215);
void pose_H_4(double *state, double *unused, double *out_1991559098167982101);
void pose_h_10(double *state, double *unused, double *out_3329497962186355200);
void pose_H_10(double *state, double *unused, double *out_5240744345197326249);
void pose_h_13(double *state, double *unused, double *out_1522921738805939979);
void pose_H_13(double *state, double *unused, double *out_1220714727164350700);
void pose_h_14(double *state, double *unused, double *out_8671268420975878781);
void pose_H_14(double *state, double *unused, double *out_1971681758171502428);
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt);
}