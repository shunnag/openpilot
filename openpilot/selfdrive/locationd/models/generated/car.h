#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void car_update_25(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_24(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_30(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_26(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_27(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_29(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_28(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_31(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_err_fun(double *nom_x, double *delta_x, double *out_2642223512286474402);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_5965036917034109146);
void car_H_mod_fun(double *state, double *out_2783139031484439289);
void car_f_fun(double *state, double dt, double *out_4597112155130649564);
void car_F_fun(double *state, double dt, double *out_7932003259043875896);
void car_h_25(double *state, double *unused, double *out_1900786877050063003);
void car_H_25(double *state, double *unused, double *out_739841618505052388);
void car_h_24(double *state, double *unused, double *out_1170704283035597041);
void car_H_24(double *state, double *unused, double *out_4006667708461456646);
void car_h_30(double *state, double *unused, double *out_5559771887198825322);
void car_H_30(double *state, double *unused, double *out_7656531959996669143);
void car_h_26(double *state, double *unused, double *out_7885298918849880649);
void car_H_26(double *state, double *unused, double *out_3001661700369003836);
void car_h_27(double *state, double *unused, double *out_479384495584155346);
void car_H_27(double *state, double *unused, double *out_5481768648196244232);
void car_h_29(double *state, double *unused, double *out_6229675880309657761);
void car_H_29(double *state, double *unused, double *out_8166763304311061327);
void car_h_28(double *state, double *unused, double *out_5441764493265448578);
void car_H_28(double *state, double *unused, double *out_1313993095742837375);
void car_h_31(double *state, double *unused, double *out_2057973545401192148);
void car_H_31(double *state, double *unused, double *out_770487580382012816);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}