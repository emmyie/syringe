// Switches of many kinds with random case values. Each way ends in a call with its own number, so what the
// program prints says which way each value went.
#include <stdio.h>
#include <limits.h>

__attribute__((noinline)) void h0(long id) { printf("%ld\n", id); }
__attribute__((noinline)) void h1(long id) { printf("%ld\n", id + 1 - 1); }
__attribute__((noinline)) void h2(long id) { printf("%ld\n", id + 2 - 2); }
__attribute__((noinline)) void h3(long id) { printf("%ld\n", id + 3 - 3); }
volatile long noise;

__attribute__((noinline)) void s0(long x) {
    switch (x) {
    case 7: h3(1000); break;
    case 11: noise += 78; h1(1001); break;
    case 3: noise += 57; h2(1002); break;
    case 8: noise ^= 32; h1(1003); break;
    case 0: noise += 70; h3(1004); break;
    case 5: h0(1005); break;
    case 10: h2(1006); break;
    case 9: noise += 17; h2(1007); break;
    case 2: h2(1008); break;
    case 4: noise ^= 58; h0(1009); break;
    case 1: noise ^= 33; h1(1010); break;
    case 6: noise ^= 73; h1(1011); break;
    default: h0(1012); break;
    }
}

__attribute__((noinline)) void s1(int x) {
    switch (x) {
    case 0: noise += 49; h1(1013); break;
    case 9: noise ^= 11; h1(1014); break;
    case 3: noise ^= 87; h3(1015); break;
    case 12: h0(1016); break;
    case 14: h1(1017); break;
    case 5: noise ^= 30; h3(1018); break;
    case 2: noise ^= 41; h3(1019); break;
    case 17: noise ^= 57; h0(1020); break;
    case 13: noise += 36; h0(1021); break;
    case 4: noise += 8; h0(1022); break;
    case 8: noise ^= 14; h0(1023); break;
    case 22: noise ^= 97; h1(1024); break;
    case 11: noise ^= 84; h3(1025); break;
    case 6: noise ^= 17; h3(1026); break;
    default: h2(1027); break;
    }
}

__attribute__((noinline)) void s2(int x) {
    switch (x) {
    case -57: noise ^= 92; h3(1028); break;
    case -45: noise += 60; h3(1029); break;
    case -47: noise ^= 23; h0(1030); break;
    case -54: noise += 52; h3(1031); break;
    case -51: noise ^= 48; h3(1032); break;
    case -43: h0(1033); break;
    case -40: h0(1034); break;
    case -39: noise += 18; h2(1035); break;
    case -48: noise ^= 86; h2(1036); break;
    case -41: noise += 31; h0(1037); break;
    case -56: noise ^= 27; h1(1038); break;
    case -49: noise ^= 89; h3(1039); break;
    case -46: noise ^= 70; h3(1040); break;
    case -53: noise += 7; h0(1041); break;
    case -44: h0(1042); break;
    default: h3(1043); break;
    }
}

__attribute__((noinline)) void s3(long x) {
    switch (x) {
    case 1000004: h1(1044); break;
    case 1000008: h3(1045); break;
    case 1000011: h3(1046); break;
    case 1000001: noise += 64; h1(1047); break;
    case 1000015: h3(1048); break;
    case 1000009: noise ^= 47; h2(1049); break;
    case 1000007: noise += 58; h3(1050); break;
    case 1000010: noise += 6; h0(1051); break;
    case 1000003: noise ^= 11; h1(1052); break;
    case 1000012: noise ^= 95; h1(1053); break;
    case 1000005: noise += 84; h0(1054); break;
    case 1000016: noise ^= 17; h3(1055); break;
    case 1000013: noise += 1; h1(1056); break;
    case 1000000: noise ^= 51; h3(1057); break;
    case 1000006: h2(1058); break;
    case 1000014: noise ^= 17; h2(1059); break;
    case 1000002: noise ^= 44; h1(1060); break;
    default: h0(1061); break;
    }
}

__attribute__((noinline)) void s4(unsigned x) {
    switch (x) {
    case 12: case 14: noise += 90; h0(1062); break;
    case 15: case 29: case 11: h2(1063); break;
    case 20: case 8: case 9: noise += 35; h0(1064); break;
    case 4: case 3: case 30: case 28: noise ^= 23; h3(1065); break;
    case 32: noise ^= 69; h1(1066); break;
    case 24: case 17: noise ^= 53; h2(1067); break;
    case 18: noise += 83; h3(1068); break;
    case 6: h0(1069); break;
    default: h0(1070); break;
    }
}

__attribute__((noinline)) void s5(long x) {
    switch ((unsigned char)x) {
    case 59: noise += 7; h0(1071); break;
    case 41: noise += 1; h1(1072); break;
    case 52: noise += 98; h2(1073); break;
    case 42: noise += 52; h0(1074); break;
    case 51: noise += 24; h3(1075); break;
    case 54: h0(1076); break;
    case 63: noise ^= 44; h1(1077); break;
    case 62: noise ^= 72; h0(1078); break;
    case 56: noise += 56; h1(1079); break;
    case 50: noise ^= 52; h0(1080); break;
    case 49: h1(1081); break;
    case 53: noise ^= 82; h1(1082); break;
    case 40: h0(1083); break;
    case 64: noise ^= 98; h2(1084); break;
    case 47: h0(1085); break;
    case 43: noise ^= 55; h2(1086); break;
    case 48: h1(1087); break;
    case 44: h2(1088); break;
    case 46: h1(1089); break;
    default: h2(1090); break;
    }
}

__attribute__((noinline)) void s6(long x) {
    switch ((signed char)x) {
    case 9: h1(1091); break;
    case 0: noise ^= 51; h0(1092); break;
    case -1: h0(1093); break;
    case -18: h1(1094); break;
    case -16: noise += 47; h3(1095); break;
    case -7: noise ^= 65; h1(1096); break;
    case -2: h0(1097); break;
    case 1: h3(1098); break;
    case -8: noise ^= 22; h2(1099); break;
    case 2: noise ^= 59; h1(1100); break;
    case -17: h0(1101); break;
    case 8: noise += 45; h3(1102); break;
    case -4: noise ^= 15; h0(1103); break;
    case -14: noise ^= 36; h1(1104); break;
    case 4: noise += 14; h1(1105); break;
    case -11: noise ^= 85; h2(1106); break;
    case -5: h3(1107); break;
    case -10: noise += 72; h1(1108); break;
    case -6: h3(1109); break;
    case -12: noise ^= 94; h0(1110); break;
    case -3: noise += 5; h3(1111); break;
    case -9: h3(1112); break;
    case -19: noise ^= 41; h0(1113); break;
    case -20: h2(1114); break;
    default: h1(1115); break;
    }
}

__attribute__((noinline)) void s7(long x) {
    switch (x & 7) {
    case 0: noise += 59; h3(1116); break;
    case 4: h1(1117); break;
    case 1: noise ^= 25; h1(1118); break;
    case 6: noise += 76; h1(1119); break;
    case 2: h1(1120); break;
    case 5: noise += 12; h0(1121); break;
    case 3: noise ^= 46; h3(1122); break;
    default: h3(1123); break;
    }
}

__attribute__((noinline)) void s8(long x) {
    switch (x & 15) {
    case 6: noise ^= 18; h2(1124); break;
    case 4: noise ^= 27; h2(1125); break;
    case 11: h1(1126); break;
    case 5: noise ^= 98; h0(1127); break;
    case 12: noise += 22; h2(1128); break;
    case 9: noise += 76; h2(1129); break;
    case 0: h2(1130); break;
    case 2: h0(1131); break;
    case 7: noise += 22; h1(1132); break;
    case 14: noise ^= 66; h1(1133); break;
    case 3: noise ^= 83; h3(1134); break;
    case 13: noise += 75; h2(1135); break;
    case 10: noise += 39; h0(1136); break;
    case 8: noise ^= 4; h2(1137); break;
    case 15: noise ^= 20; h3(1138); break;
    case 1: noise += 88; h1(1139); break;
    default: h0(1140); break;
    }
}

__attribute__((noinline)) void s9(long x) {
    switch ((x >> 3) & 31) {
    case 12: noise ^= 5; h2(1141); break;
    case 15: h3(1142); break;
    case 6: noise ^= 25; h3(1143); break;
    case 11: noise += 98; h0(1144); break;
    case 7: noise += 98; h3(1145); break;
    case 13: h3(1146); break;
    case 14: noise += 26; h1(1147); break;
    case 18: noise += 78; h0(1148); break;
    case 10: h0(1149); break;
    case 17: noise ^= 36; h0(1150); break;
    case 9: noise += 5; h2(1151); break;
    case 5: h3(1152); break;
    case 8: h1(1153); break;
    default: h1(1154); break;
    }
}

__attribute__((noinline)) void s10(long x) {
    if (x < 90 || x > 130) { h1(7); return; }
    switch (x) {
    case 107: noise += 18; h3(1155); break;
    case 100: noise ^= 52; h3(1156); break;
    case 106: noise ^= 34; h3(1157); break;
    case 104: h3(1158); break;
    case 105: h3(1159); break;
    case 114: noise ^= 55; h2(1160); break;
    case 101: noise ^= 88; h2(1161); break;
    case 115: h2(1162); break;
    case 108: noise += 7; h0(1163); break;
    case 110: noise += 41; h1(1164); break;
    case 111: noise += 77; h2(1165); break;
    case 112: noise += 34; h1(1166); break;
    case 102: h3(1167); break;
    default: h0(1168); break;
    }
}

__attribute__((noinline)) void s11(long x) {
    switch ((short)x) {
    case 8: h3(1169); break;
    case 4: h2(1170); break;
    case 2: noise ^= 26; h1(1171); break;
    case -7: h0(1172); break;
    case -6: noise ^= 30; h1(1173); break;
    case 1: noise += 28; h1(1174); break;
    case 6: noise ^= 36; h0(1175); break;
    case 5: h1(1176); break;
    case -2: noise ^= 21; h1(1177); break;
    case 9: noise ^= 20; h2(1178); break;
    case -1: noise += 72; h3(1179); break;
    case -4: noise += 24; h0(1180); break;
    case -3: noise += 41; h2(1181); break;
    case -5: noise ^= 74; h2(1182); break;
    case -9: h2(1183); break;
    default: h0(1184); break;
    }
}

__attribute__((noinline)) void s12(int x) {
    switch (x) {
    case 2147483642: noise += 51; h0(1185); break;
    case 2147483639: h2(1186); break;
    case 2147483645: noise ^= 16; h0(1187); break;
    case 2147483641: noise += 79; h1(1188); break;
    case 2147483637: h1(1189); break;
    case 2147483640: noise += 67; h1(1190); break;
    case 2147483643: noise ^= 16; h2(1191); break;
    case 2147483636: noise ^= 42; h3(1192); break;
    case 2147483638: noise ^= 98; h1(1193); break;
    case 2147483644: noise += 88; h0(1194); break;
    case 2147483646: noise ^= 3; h2(1195); break;
    default: h0(1196); break;
    }
}

__attribute__((noinline)) void s13(int x) {
    switch (x) {
    case -2147483639: noise += 22; h3(1197); break;
    case -2147483640: h2(1198); break;
    case -2147483644: noise += 13; h1(1199); break;
    case -2147483637: h3(1200); break;
    case -2147483648: h1(1201); break;
    case -2147483647: noise ^= 48; h2(1202); break;
    case -2147483642: noise ^= 42; h0(1203); break;
    case -2147483638: noise += 47; h2(1204); break;
    case -2147483645: noise += 67; h3(1205); break;
    case -2147483646: h1(1206); break;
    case -2147483641: noise += 56; h2(1207); break;
    case -2147483643: h1(1208); break;
    default: h2(1209); break;
    }
}

__attribute__((noinline)) void s14(long x) {
    switch (x) {
    case 1099511627777: h3(1210); break;
    case 1099511627789: noise ^= 23; h0(1211); break;
    case 1099511627788: noise += 34; h3(1212); break;
    case 1099511627779: noise += 22; h0(1213); break;
    case 1099511627787: noise += 88; h1(1214); break;
    case 1099511627783: noise ^= 20; h2(1215); break;
    case 1099511627786: noise ^= 87; h0(1216); break;
    case 1099511627778: noise += 93; h2(1217); break;
    case 1099511627776: noise += 2; h1(1218); break;
    case 1099511627780: noise += 91; h1(1219); break;
    case 1099511627785: h2(1220); break;
    case 1099511627782: noise ^= 40; h0(1221); break;
    case 1099511627784: noise += 88; h0(1222); break;
    default: h3(1223); break;
    }
}

__attribute__((noinline)) void s15(long x) {
    switch ((unsigned char)x) {
    case 15: case 49: case 18: case 52: case 16: case 59: case 24: case 56: case 41: case 50: case 20: case 11: h2(1224); break;
    case 13: h2(1225); break;
    case 30: case 55: case 31: case 25: h2(1226); break;
    case 45: case 43: case 14: case 63: case 38: noise += 96; h2(1227); break;
    case 58: case 33: case 2: case 1: case 7: noise ^= 39; h3(1228); break;
    case 47: case 28: case 57: case 19: case 46: case 53: case 5: case 44: case 17: case 48: noise += 28; h2(1229); break;
    case 4: case 23: case 62: case 21: case 42: case 32: case 34: case 39: case 37: case 60: case 0: h3(1230); break;
    case 51: case 9: noise ^= 46; h1(1231); break;
    default: h0(1232); break;
    }
}

__attribute__((noinline)) void s16(long x) {
    switch (x) {
    case 13: noise += 41; h3(1233); break;
    case 18: noise ^= 14; h3(1234); break;
    case 19: noise ^= 93; h0(1235); break;
    case 17: h3(1236); break;
    case 11: noise += 30; h3(1237); break;
    case 14: noise ^= 44; h2(1238); break;
    case 10: noise += 43; h0(1239); break;
    case 16: noise ^= 44; h3(1240); break;
    case 15: h3(1241); break;
    case 12: h3(1242); break;
    default: h0(1243); break;
    }
    switch (x + 190) {
    case 203: h3(1244); break;
    case 208: h3(1245); break;
    case 207: noise ^= 34; h2(1246); break;
    case 205: h1(1247); break;
    case 206: noise += 9; h2(1248); break;
    case 204: noise += 58; h2(1249); break;
    case 210: noise ^= 27; h0(1250); break;
    case 211: h3(1251); break;
    case 202: h1(1252); break;
    case 200: noise ^= 87; h1(1253); break;
    case 209: noise ^= 73; h3(1254); break;
    case 201: noise ^= 43; h2(1255); break;
    default: h1(1256); break;
    }
}

__attribute__((noinline)) void s17(long x) {
    long v = x;
    for (int n = 0; n < 1; n++) {
    switch (v % 11) {
    case 8: noise ^= 93; h2(1257); break;
    case 1: noise += 1; h0(1258); break;
    case 6: noise += 62; h3(1259); break;
    case 4: noise ^= 55; h3(1260); break;
    case 3: h0(1261); break;
    case 5: noise ^= 11; h2(1262); break;
    case 7: noise ^= 98; h2(1263); break;
    case 2: noise += 36; h0(1264); break;
    case 0: noise ^= 62; h0(1265); break;
    default: h0(1266); break;
    }
    }
}

__attribute__((noinline)) void s18(long x) {
    static unsigned char seen[256];
    seen[x & 255] = (unsigned char)x;
    switch (seen[x & 255]) {
    case 2: h2(1267); break;
    case 11: noise += 89; h3(1268); break;
    case 3: noise ^= 44; h3(1269); break;
    case 10: h3(1270); break;
    case 17: h3(1271); break;
    case 9: noise ^= 8; h1(1272); break;
    case 18: noise ^= 30; h1(1273); break;
    case 7: noise ^= 14; h3(1274); break;
    case 4: noise += 40; h3(1275); break;
    case 5: noise ^= 68; h1(1276); break;
    case 12: noise ^= 74; h0(1277); break;
    case 14: h1(1278); break;
    case 8: noise ^= 92; h3(1279); break;
    case 1: noise ^= 46; h0(1280); break;
    case 13: noise += 41; h0(1281); break;
    case 6: noise += 85; h3(1282); break;
    case 19: noise ^= 10; h0(1283); break;
    case 0: noise ^= 37; h3(1284); break;
    default: h2(1285); break;
    }
}

int main(void) {
    static const long v0[] = {-100L, -5L, -3L, -1L, 0L, 1L, 2L, 3L, 4L, 5L, 6L, 7L, 8L, 9L, 10L, 11L, 12L, 15L, 18L, 111L};
    for (unsigned i = 0; i < sizeof v0 / sizeof *v0; i++) { printf("0 %ld ", v0[i]); s0(v0[i]); }
    static const long v1[] = {-100L, -5L, -4L, -1L, 0L, 1L, 2L, 3L, 4L, 5L, 6L, 8L, 9L, 11L, 12L, 13L, 14L, 17L, 18L, 22L, 23L, 28L, 30L, 122L};
    for (unsigned i = 0; i < sizeof v1 / sizeof *v1; i++) { printf("1 %ld ", v1[i]); s1(v1[i]); }
    static const long v2[] = {-157L, -63L, -58L, -57L, -56L, -54L, -53L, -51L, -50L, -49L, -48L, -47L, -46L, -45L, -44L, -43L, -41L, -40L, -39L, -38L, -34L, -32L, -31L, -1L, 0L, 1L, 61L};
    for (unsigned i = 0; i < sizeof v2 / sizeof *v2; i++) { printf("2 %ld ", v2[i]); s2(v2[i]); }
    static const long v3[] = {-1L, 0L, 1L, 999900L, 999993L, 999996L, 999999L, 1000000L, 1000001L, 1000002L, 1000003L, 1000004L, 1000005L, 1000006L, 1000007L, 1000008L, 1000009L, 1000010L, 1000011L, 1000012L, 1000013L, 1000014L, 1000015L, 1000016L, 1000017L, 1000019L, 1000116L, 4295967296L, 4295967299L};
    for (unsigned i = 0; i < sizeof v3 / sizeof *v3; i++) { printf("3 %ld ", v3[i]); s3(v3[i]); }
    static const long v4[] = {-97L, -4L, -3L, -1L, 0L, 1L, 2L, 3L, 4L, 6L, 8L, 9L, 10L, 11L, 12L, 14L, 15L, 17L, 18L, 20L, 24L, 28L, 29L, 30L, 31L, 32L, 33L, 36L, 37L, 132L, 2147483648L, 4294967295L};
    for (unsigned i = 0; i < sizeof v4 / sizeof *v4; i++) { printf("4 %ld ", v4[i]); s4(v4[i]); }
    static const long v5[] = {-200L, -60L, -1L, 0L, 1L, 32L, 35L, 38L, 39L, 40L, 41L, 42L, 43L, 44L, 46L, 47L, 48L, 49L, 50L, 51L, 52L, 53L, 54L, 56L, 57L, 59L, 62L, 63L, 64L, 65L, 67L, 72L, 164L, 297L, 556L};
    for (unsigned i = 0; i < sizeof v5 / sizeof *v5; i++) { printf("5 %ld ", v5[i]); s5(v5[i]); }
    static const long v6[] = {-129L, -120L, -28L, -21L, -20L, -19L, -18L, -17L, -16L, -14L, -12L, -11L, -10L, -9L, -8L, -7L, -6L, -5L, -4L, -3L, -2L, -1L, 0L, 1L, 2L, 4L, 5L, 8L, 9L, 10L, 14L, 16L, 109L, 128L, 236L};
    for (unsigned i = 0; i < sizeof v6 / sizeof *v6; i++) { printf("6 %ld ", v6[i]); s6(v6[i]); }
    static const long v7[] = {-100L, -8L, -6L, -1L, 0L, 1L, 2L, 3L, 4L, 5L, 6L, 7L, 8L, 10L, 13L, 15L, 107L, 123456789L};
    for (unsigned i = 0; i < sizeof v7 / sizeof *v7; i++) { printf("7 %ld ", v7[i]); s7(v7[i]); }
    static const long v8[] = {-100L, -16L, -8L, -7L, -3L, -2L, -1L, 0L, 1L, 2L, 3L, 4L, 5L, 6L, 7L, 8L, 9L, 10L, 11L, 12L, 13L, 14L, 15L, 16L, 19L, 22L, 23L, 31L, 115L};
    for (unsigned i = 0; i < sizeof v8 / sizeof *v8; i++) { printf("8 %ld ", v8[i]); s8(v8[i]); }
    static const long v9[] = {6L, 14L, 18L, 38L, 40L, 54L, 60L, 71L, 77L, 81L, 90L, 102L, 106L, 112L, 126L, 141L, 150L, 156L, 184L, 948L};
    for (unsigned i = 0; i < sizeof v9 / sizeof *v9; i++) { printf("9 %ld ", v9[i]); s9(v9[i]); }
    static const long v10[] = {-1L, 0L, 1L, 89L, 90L, 96L, 99L, 100L, 101L, 102L, 103L, 104L, 105L, 106L, 107L, 108L, 110L, 111L, 112L, 114L, 115L, 116L, 117L, 118L, 120L, 130L, 131L, 215L};
    for (unsigned i = 0; i < sizeof v10 / sizeof *v10; i++) { printf("10 %ld ", v10[i]); s10(v10[i]); }
    static const long v11[] = {-32768L, -109L, -14L, -13L, -11L, -10L, -9L, -8L, -7L, -6L, -5L, -4L, -3L, -2L, -1L, 0L, 1L, 2L, 4L, 5L, 6L, 8L, 9L, 10L, 12L, 13L, 109L, 32767L, 65527L};
    for (unsigned i = 0; i < sizeof v11 / sizeof *v11; i++) { printf("11 %ld ", v11[i]); s11(v11[i]); }
    static const long v12[] = {-2147483648L, -1L, 0L, 1L, 2147483536L, 2147483628L, 2147483629L, 2147483633L, 2147483635L, 2147483636L, 2147483637L, 2147483638L, 2147483639L, 2147483640L, 2147483641L, 2147483642L, 2147483643L, 2147483644L, 2147483645L, 2147483646L, 2147483647L, 2147483651L, 2147483652L, 2147483745L};
    for (unsigned i = 0; i < sizeof v12 / sizeof *v12; i++) { printf("12 %ld ", v12[i]); s12(v12[i]); }
    static const long v13[] = {-2147483747L, -2147483654L, -2147483650L, -2147483648L, -2147483647L, -2147483646L, -2147483645L, -2147483644L, -2147483643L, -2147483642L, -2147483641L, -2147483640L, -2147483639L, -2147483638L, -2147483637L, -2147483636L, -2147483634L, -2147483631L, -2147483630L, -2147483629L, -2147483537L, -1L, 0L, 1L, 2147483647L};
    for (unsigned i = 0; i < sizeof v13 / sizeof *v13; i++) { printf("13 %ld ", v13[i]); s13(v13[i]); }
    static const long v14[] = {-1L, 0L, 1L, 4294967296L, 1099511627676L, 1099511627768L, 1099511627769L, 1099511627770L, 1099511627771L, 1099511627774L, 1099511627775L, 1099511627776L, 1099511627777L, 1099511627778L, 1099511627779L, 1099511627780L, 1099511627781L, 1099511627782L, 1099511627783L, 1099511627784L, 1099511627785L, 1099511627786L, 1099511627787L, 1099511627788L, 1099511627789L, 1099511627790L, 1099511627795L, 1099511627889L, 2199023255552L};
    for (unsigned i = 0; i < sizeof v14 / sizeof *v14; i++) { printf("14 %ld ", v14[i]); s14(v14[i]); }
    static const long v15[] = {-100L, -2L, -1L, 0L, 1L, 2L, 4L, 5L, 7L, 9L, 11L, 12L, 13L, 14L, 15L, 16L, 17L, 18L, 19L, 20L, 21L, 23L, 24L, 25L, 28L, 30L, 31L, 32L, 33L, 34L, 37L, 38L, 39L, 40L, 41L, 42L, 43L, 44L, 45L, 46L, 47L, 48L, 49L, 50L, 51L, 52L, 53L, 55L, 56L, 57L, 58L, 59L, 60L, 61L, 62L, 63L, 64L, 65L, 66L, 163L, 255L, 261L};
    for (unsigned i = 0; i < sizeof v15 / sizeof *v15; i++) { printf("15 %ld ", v15[i]); s15(v15[i]); }
    static const long v16[] = {-90L, -1L, 0L, 1L, 4L, 5L, 8L, 9L, 10L, 11L, 12L, 13L, 14L, 15L, 16L, 17L, 18L, 19L, 20L, 22L, 27L, 30L, 119L};
    for (unsigned i = 0; i < sizeof v16 / sizeof *v16; i++) { printf("16 %ld ", v16[i]); s16(v16[i]); }
    static const long v17[] = {-100L, -5L, -4L, -3L, -1L, 0L, 1L, 2L, 3L, 4L, 5L, 6L, 7L, 8L, 9L, 10L, 11L, 12L, 14L, 16L, 22L, 108L};
    for (unsigned i = 0; i < sizeof v17 / sizeof *v17; i++) { printf("17 %ld ", v17[i]); s17(v17[i]); }
    static const long v18[] = {-100L, -1L, 0L, 1L, 2L, 3L, 4L, 5L, 6L, 7L, 8L, 9L, 10L, 11L, 12L, 13L, 14L, 17L, 18L, 19L, 20L, 21L, 23L, 25L, 26L, 27L, 119L, 255L};
    for (unsigned i = 0; i < sizeof v18 / sizeof *v18; i++) { printf("18 %ld ", v18[i]); s18(v18[i]); }
    return 0;
}
