// SPDX-License-Identifier: GPL-2.0
/* Only fixed public boundary vectors, selected at module load. */
#include <linux/module.h>
#include <linux/crypto.h>
#include <linux/scatterlist.h>
#include <linux/slab.h>
#include <crypto/skcipher.h>
#include <crypto/hash.h>
#include "vectors.h"
static unsigned int case_index, completed_jobs;
module_param(case_index, uint, 0400);
module_param(completed_jobs, uint, 0444);

static int __init boundary_init(void)
{
 const struct fixed_case *v;
 struct scatterlist src[8], dst[8];
 u8 *in[8] = {0}, *out[8] = {0}, *digest = NULL;
 u8 key[64], iv[16];
 unsigned int parts, i, off, todo, op;
 int ret = -ENOMEM;
 struct crypto_skcipher *cipher = NULL;
 struct skcipher_request *creq = NULL;
 struct crypto_ahash *hash = NULL;
 struct ahash_request *hreq = NULL;
 DECLARE_CRYPTO_WAIT(wait);
 if (case_index >= ARRAY_SIZE(fixed_cases))
  return -EINVAL;
 v = &fixed_cases[case_index];
 parts = max(1U, DIV_ROUND_UP(v->len, 4096U));
 sg_init_table(src, parts); sg_init_table(dst, parts);
 for (i = 0, off = 0; i < parts; i++, off += todo) {
  todo = min(4096U, v->len - off);
  in[i] = kmalloc(max(1U, todo), GFP_KERNEL);
  out[i] = kmalloc(todo + 2, GFP_KERNEL);
  if (!in[i] || !out[i])
   goto done;
  sg_set_buf(&src[i], in[i], todo);
  sg_set_buf(&dst[i], out[i] + v->misaligned, todo);
 }
 if (v->hash) {
  hash = crypto_alloc_ahash(v->driver, 0, 0);
  if (IS_ERR(hash)) { ret = PTR_ERR(hash); hash = NULL; goto done; }
  if (strcmp(crypto_tfm_alg_driver_name(crypto_ahash_tfm(hash)), v->driver)) { ret = -ENODEV; goto done; }
  hreq = ahash_request_alloc(hash, GFP_KERNEL);
  digest = kmalloc(v->digest, GFP_KERNEL);
  if (!hreq || !digest)
   goto done;
  for (i = 0, off = 0; i < parts; i++) {
   todo = src[i].length;
   for (unsigned int j = 0; j < todo; j++) in[i][j] = ((off + j) * 7 + 11) & 255;
   off += todo;
  }
  ahash_request_set_callback(hreq, CRYPTO_TFM_REQ_MAY_BACKLOG | CRYPTO_TFM_REQ_MAY_SLEEP, crypto_req_done, &wait);
  ahash_request_set_crypt(hreq, src, digest, v->len);
  ret = crypto_wait_req(crypto_ahash_digest(hreq), &wait);
  if (!ret && memcmp(digest, v->ref, v->digest)) ret = -EBADMSG;
  if (!ret) completed_jobs++;
 } else {
  cipher = crypto_alloc_skcipher(v->driver, 0, 0);
  if (IS_ERR(cipher)) { ret = PTR_ERR(cipher); cipher = NULL; goto done; }
  if (strcmp(crypto_tfm_alg_driver_name(crypto_skcipher_tfm(cipher)), v->driver)) { ret = -ENODEV; goto done; }
  creq = skcipher_request_alloc(cipher, GFP_KERNEL);
  if (!creq)
   goto done;
  for (i = 0; i < v->keylen; i++) key[i] = i;
  ret = crypto_skcipher_setkey(cipher, key, v->keylen);
  if (ret)
   goto done;
  skcipher_request_set_callback(creq, CRYPTO_TFM_REQ_MAY_BACKLOG | CRYPTO_TFM_REQ_MAY_SLEEP, crypto_req_done, &wait);
  for (op = 0; op < 2; op++) {
   for (i = 0, off = 0; i < parts; i++) {
    todo = src[i].length;
    if (op) memcpy(in[i], v->ref + off, todo);
    else for (unsigned int j = 0; j < todo; j++) in[i][j] = ((off + j) * 29 + 7) & 255;
    memset(out[i], 0xa5, todo + 2); off += todo;
   }
   memcpy(iv, fixed_iv, sizeof(iv));
   skcipher_request_set_crypt(creq, src, dst, v->len, v->driver[0] == 'e' ? NULL : iv);
   ret = crypto_wait_req(op ? crypto_skcipher_decrypt(creq) : crypto_skcipher_encrypt(creq), &wait);
   if (ret)
    goto done;
   for (i = 0, off = 0; i < parts; i++) {
    todo = dst[i].length;
    if (op) {
     for (unsigned int j = 0; j < todo; j++) if (out[i][j + v->misaligned] != (((off + j) * 29 + 7) & 255)) { ret = -EBADMSG; goto done; }
    } else if (memcmp(out[i] + v->misaligned, v->ref + off, todo)) { ret = -EBADMSG; goto done; }
    if ((v->misaligned && out[i][0] != 0xa5) || out[i][todo + v->misaligned] != 0xa5) { ret = -EOVERFLOW; goto done; }
    off += todo;
   }
   completed_jobs++;
  }
 }
done:
 if (hreq) ahash_request_free(hreq);
 if (hash) crypto_free_ahash(hash);
 if (creq) skcipher_request_free(creq);
 if (cipher) crypto_free_skcipher(cipher);
 kfree(digest);
 for (i = 0; i < parts; i++) { kfree(out[i]); kfree(in[i]); }
 if (ret) pr_err("rkcrypto_boundary73: case=%u driver=%s error=%d\n", case_index, v->driver, ret);
 else pr_info("rkcrypto_boundary73: PASS case=%u jobs=%u\n", case_index, completed_jobs);
 return ret;
}
static void __exit boundary_exit(void) { }
module_init(boundary_init);
module_exit(boundary_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Fixed native crypto boundary and fallback diagnostic");
