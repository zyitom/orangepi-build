// SPDX-License-Identifier: GPL-2.0
/* Fixed public known-answer vectors through the kernel crypto API.
 * No user input, device, writable parameter, or exported crypto service.
 */
#include <linux/module.h>
#include <linux/crypto.h>
#include <linux/scatterlist.h>
#include <linux/slab.h>
#include <crypto/skcipher.h>
#include <crypto/hash.h>
#include "vectors.h"

static unsigned int completed_jobs;
module_param(completed_jobs, uint, 0444);

static int kat_cipher(const struct kat_cipher *v)
{
 struct crypto_skcipher *tfm;
 struct skcipher_request *req;
 struct scatterlist src, dst;
 DECLARE_CRYPTO_WAIT(wait);
 u8 *input, *output, *iv;
 int ret = -ENOMEM, decrypt;

 tfm = crypto_alloc_skcipher(v->driver, 0, 0);
 if (IS_ERR(tfm))
  return PTR_ERR(tfm);
 if (strcmp(crypto_tfm_alg_driver_name(crypto_skcipher_tfm(tfm)), v->driver)) {
  ret = -ENODEV;
  goto free_tfm;
 }
 req = skcipher_request_alloc(tfm, GFP_KERNEL);
 if (!req)
  goto free_tfm;
 input = kmalloc(sizeof(kat_plain), GFP_KERNEL);
 output = kmalloc(sizeof(kat_plain), GFP_KERNEL);
 iv = kmemdup(kat_iv, sizeof(kat_iv), GFP_KERNEL);
 if (!input || !output || !iv)
  goto free_buffers;
 ret = crypto_skcipher_setkey(tfm, v->key, v->keylen);
 if (ret)
  goto free_buffers;
 skcipher_request_set_callback(req, CRYPTO_TFM_REQ_MAY_BACKLOG | CRYPTO_TFM_REQ_MAY_SLEEP,
                               crypto_req_done, &wait);
 for (decrypt = 0; decrypt < 2; decrypt++) {
  memcpy(input, decrypt ? v->encrypted : kat_plain, sizeof(kat_plain));
  memset(output, 0xa5, sizeof(kat_plain));
  memcpy(iv, kat_iv, sizeof(kat_iv));
  sg_init_one(&src, input, sizeof(kat_plain));
  sg_init_one(&dst, output, sizeof(kat_plain));
  skcipher_request_set_crypt(req, &src, &dst, sizeof(kat_plain), v->has_iv ? iv : NULL);
  ret = crypto_wait_req(decrypt ? crypto_skcipher_decrypt(req) : crypto_skcipher_encrypt(req), &wait);
  if (ret)
   goto free_buffers;
  if (memcmp(output, decrypt ? kat_plain : v->encrypted, sizeof(kat_plain))) {
   ret = -EBADMSG;
   goto free_buffers;
  }
  completed_jobs++;
 }
free_buffers:
 kfree(iv);
 kfree(output);
 kfree(input);
 skcipher_request_free(req);
free_tfm:
 crypto_free_skcipher(tfm);
 return ret;
}

static int kat_hash(const struct kat_hash *v)
{
 struct crypto_ahash *tfm;
 struct ahash_request *req;
 struct scatterlist src;
 DECLARE_CRYPTO_WAIT(wait);
 u8 *input, *output;
 int ret = -ENOMEM;

 tfm = crypto_alloc_ahash(v->driver, 0, 0);
 if (IS_ERR(tfm))
  return PTR_ERR(tfm);
 if (strcmp(crypto_tfm_alg_driver_name(crypto_ahash_tfm(tfm)), v->driver) ||
     crypto_ahash_digestsize(tfm) != v->size) {
  ret = -ENODEV;
  goto free_tfm;
 }
 req = ahash_request_alloc(tfm, GFP_KERNEL);
 if (!req)
  goto free_tfm;
 input = kmemdup(kat_plain, sizeof(kat_plain), GFP_KERNEL);
 output = kmalloc(v->size, GFP_KERNEL);
 if (!input || !output)
  goto free_buffers;
 memset(output, 0xa5, v->size);
 sg_init_one(&src, input, sizeof(kat_plain));
 ahash_request_set_callback(req, CRYPTO_TFM_REQ_MAY_BACKLOG | CRYPTO_TFM_REQ_MAY_SLEEP,
                           crypto_req_done, &wait);
 ahash_request_set_crypt(req, &src, output, sizeof(kat_plain));
 ret = crypto_wait_req(crypto_ahash_digest(req), &wait);
 if (!ret && memcmp(output, v->digest, v->size))
  ret = -EBADMSG;
 if (!ret)
  completed_jobs++;
free_buffers:
 kfree(output);
 kfree(input);
 ahash_request_free(req);
free_tfm:
 crypto_free_ahash(tfm);
 return ret;
}

static int __init rkcrypto_hwkat_init(void)
{
 unsigned int i;
 int ret;
 for (i = 0; i < ARRAY_SIZE(kat_ciphers); i++) {
  ret = kat_cipher(&kat_ciphers[i]);
  if (ret) {
   pr_err("rkcrypto_hwkat: FAIL %s key_bytes=%u error=%d completed=%u\n",
          kat_ciphers[i].driver, kat_ciphers[i].keylen, ret, completed_jobs);
   return ret;
  }
 }
 for (i = 0; i < ARRAY_SIZE(kat_hashes); i++) {
  ret = kat_hash(&kat_hashes[i]);
  if (ret) {
   pr_err("rkcrypto_hwkat: FAIL %s error=%d completed=%u\n",
          kat_hashes[i].driver, ret, completed_jobs);
   return ret;
  }
 }
 pr_info("rkcrypto_hwkat: PASS jobs=%u fixed independent AES/hash vectors, explicit hardware driver names\n", completed_jobs);
 return 0;
}

static void __exit rkcrypto_hwkat_exit(void) { }
module_init(rkcrypto_hwkat_init);
module_exit(rkcrypto_hwkat_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Fixed known-answer hardware crypto diagnostic; no user crypto API");
