/* Rank is split between the public context and the candidate card. */
#define HIDDEN 96
#define PARAMS (RANK + 2)

float normal_cdf(float x) {
    return .5f * (1.f + erf(x * .7071067811865475f));
}

float gelu_gradient(float x, float cdf) {
    return cdf + .3989422804014327f * x * exp(-.5f * x * x);
}

__kernel void derivatives(__global const float *base, __global const float *phi,
                          __global const float *output, __global const float *target,
                          __global const float *weight, __global const float *theta,
                          __global float4 *terms, int count) {
    int group = get_group_id(0), sample = group % count, model = group / count;
    int j = get_local_id(0);
    __local float logits[128];
    float delta_h = 0.f, grad_a = 0.f, grad_b = 0.f, out = 0.f;
    if (j < HIDDEN) {
        __global const float *param = theta + (model * HIDDEN + j) * PARAMS;
        __global const float *a = phi + 2 * sample * RANK;
        float za = base[2 * sample * HIDDEN + j] + param[1];
        float zb = base[(2 * sample + 1) * HIDDEN + j] + param[1];
        for (int k = 0; k < RANK; ++k) {
            za += a[k] * param[2 + k];
            zb += a[RANK + k] * param[2 + k];
        }
        float ca = normal_cdf(za), cb = normal_cdf(zb);
        delta_h = za * ca - zb * cb;
        out = output[j] + param[0];
        grad_a = out * gelu_gradient(za, ca);
        grad_b = out * gelu_gradient(zb, cb);
    }
    logits[j] = out * delta_h;
    barrier(CLK_LOCAL_MEM_FENCE);
    for (int offset = 64; offset > 0; offset >>= 1) {
        if (j < offset) logits[j] += logits[j + offset];
        barrier(CLK_LOCAL_MEM_FENCE);
    }
    if (j < HIDDEN) {
        float residual = (1.f / (1.f + exp(-clamp(logits[0], -40.f, 40.f))) - target[sample]) * weight[group];
        terms[group * HIDDEN + j] = residual * (float4)(delta_h, grad_a, grad_b, 0.f);
    }
}

__kernel void adam(__global const float4 *terms, __global const float *phi,
                   __global float *theta, __global float *first, __global float *second,
                   int count, float decay, float rate, float correction1, float correction2) {
    int group = get_group_id(0), model = group / (HIDDEN / 8);
    int lane = get_local_id(0), column = lane % 8, row = lane / 8;
    int j = (group % (HIDDEN / 8)) * 8 + column;
    __local float partial[PARAMS][128];
    float accum[PARAMS] = {0.f};
    for (int s = row; s < count; s += 16) {
        float4 d = terms[(model * count + s) * HIDDEN + j];
        __global const float *a = phi + 2 * s * RANK;
        accum[0] += d.x;
        accum[1] += d.y - d.z;
        for (int k = 0; k < RANK; ++k) accum[k + 2] += d.y * a[k] - d.z * a[RANK + k];
    }
    for (int k = 0; k < PARAMS; ++k) partial[k][lane] = accum[k];
    barrier(CLK_LOCAL_MEM_FENCE);
    for (int jump = 64; jump >= 8; jump >>= 1) {
        if (lane < jump) {
            for (int k = 0; k < PARAMS; ++k) partial[k][lane] += partial[k][lane + jump];
        }
        barrier(CLK_LOCAL_MEM_FENCE);
    }
    if (row == 0) {
        for (int k = 0; k < PARAMS; ++k) {
            int pos = (model * HIDDEN + j) * PARAMS + k;
            float grad = partial[k][column] + decay * theta[pos];
            float m = .9f * first[pos] + .1f * grad;
            float v = .999f * second[pos] + .001f * grad * grad;
            first[pos] = m;
            second[pos] = v;
            theta[pos] -= rate * (m / correction1) / (sqrt(v / correction2) + ADAM_EPSILON);
        }
    }
}
