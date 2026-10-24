use std::slice;

// ============================================================================
// 1. SHA-256 Nativo (FIPS 180-4) — Storage Integrity & Cache Busting
// ============================================================================

const K256: [u32; 64] = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

#[inline]
fn sha256_compress(state: &mut [u32; 8], block: &[u8; 64]) {
    let mut w = [0u32; 64];
    for i in 0..16 {
        let j = i * 4;
        w[i] = u32::from_be_bytes([block[j], block[j + 1], block[j + 2], block[j + 3]]);
    }
    for i in 16..64 {
        let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
        let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16]
            .wrapping_add(s0)
            .wrapping_add(w[i - 7])
            .wrapping_add(s1);
    }

    let mut a = state[0];
    let mut b = state[1];
    let mut c = state[2];
    let mut d = state[3];
    let mut e = state[4];
    let mut f = state[5];
    let mut g = state[6];
    let mut h = state[7];

    for i in 0..64 {
        let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
        let ch = (e & f) ^ ((!e) & g);
        let temp1 = h
            .wrapping_add(s1)
            .wrapping_add(ch)
            .wrapping_add(K256[i])
            .wrapping_add(w[i]);
        let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
        let maj = (a & b) ^ (a & c) ^ (b & c);
        let temp2 = s0.wrapping_add(maj);

        h = g;
        g = f;
        f = e;
        e = d.wrapping_add(temp1);
        d = c;
        c = b;
        b = a;
        a = temp1.wrapping_add(temp2);
    }

    state[0] = state[0].wrapping_add(a);
    state[1] = state[1].wrapping_add(b);
    state[2] = state[2].wrapping_add(c);
    state[3] = state[3].wrapping_add(d);
    state[4] = state[4].wrapping_add(e);
    state[5] = state[5].wrapping_add(f);
    state[6] = state[6].wrapping_add(g);
    state[7] = state[7].wrapping_add(h);
}

pub fn sha256_digest(data: &[u8]) -> [u8; 32] {
    let mut state: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    ];

    let chunks = data.chunks_exact(64);
    let rem = chunks.remainder();
    for chunk in chunks {
        let mut block = [0u8; 64];
        block.copy_from_slice(chunk);
        sha256_compress(&mut state, &block);
    }

    let mut tail = [0u8; 128];
    tail[..rem.len()].copy_from_slice(rem);
    tail[rem.len()] = 0x80;

    let bit_len = (data.len() as u64) * 8;
    let total_tail_len = if rem.len() < 56 { 64 } else { 128 };
    tail[total_tail_len - 8..total_tail_len].copy_from_slice(&bit_len.to_be_bytes());

    let mut block0 = [0u8; 64];
    block0.copy_from_slice(&tail[..64]);
    sha256_compress(&mut state, &block0);

    if total_tail_len == 128 {
        let mut block1 = [0u8; 64];
        block1.copy_from_slice(&tail[64..128]);
        sha256_compress(&mut state, &block1);
    }

    let mut out = [0u8; 32];
    for (i, word) in state.iter().enumerate() {
        out[i * 4..(i + 1) * 4].copy_from_slice(&word.to_be_bytes());
    }
    out
}

pub fn sha256_hex_string(data: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let digest = sha256_digest(data);
    let mut out = Vec::with_capacity(64);
    for b in digest {
        out.push(HEX[(b >> 4) as usize]);
        out.push(HEX[(b & 0x0f) as usize]);
    }
    unsafe { String::from_utf8_unchecked(out) }
}

// ============================================================================
// 2. SHA-1 + UUIDv5 Determinístico (RFC 4122) — Migração ETL (legacy_to_uuid)
// ============================================================================

pub fn sha1_digest(data: &[u8]) -> [u8; 20] {
    let mut h0: u32 = 0x67452301;
    let mut h1: u32 = 0xefcdab89;
    let mut h2: u32 = 0x98badcfe;
    let mut h3: u32 = 0x10325476;
    let mut h4: u32 = 0xc3d2e1f0;

    let compress = |block: &[u8; 64],
                    h0: &mut u32,
                    h1: &mut u32,
                    h2: &mut u32,
                    h3: &mut u32,
                    h4: &mut u32| {
        let mut w = [0u32; 80];
        for i in 0..16 {
            let j = i * 4;
            w[i] = u32::from_be_bytes([block[j], block[j + 1], block[j + 2], block[j + 3]]);
        }
        for i in 16..80 {
            w[i] = (w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16]).rotate_left(1);
        }

        let mut a = *h0;
        let mut b = *h1;
        let mut c = *h2;
        let mut d = *h3;
        let mut e = *h4;

        for i in 0..80 {
            let (f, k) = match i {
                0..=19 => ((b & c) | ((!b) & d), 0x5a827999u32),
                20..=39 => (b ^ c ^ d, 0x6ed9eba1u32),
                40..=59 => ((b & c) | (b & d) | (c & d), 0x8f1bbcdcu32),
                _ => (b ^ c ^ d, 0xca62c1d6u32),
            };
            let temp = a
                .rotate_left(5)
                .wrapping_add(f)
                .wrapping_add(e)
                .wrapping_add(k)
                .wrapping_add(w[i]);
            e = d;
            d = c;
            c = b.rotate_left(30);
            b = a;
            a = temp;
        }

        *h0 = h0.wrapping_add(a);
        *h1 = h1.wrapping_add(b);
        *h2 = h2.wrapping_add(c);
        *h3 = h3.wrapping_add(d);
        *h4 = h4.wrapping_add(e);
    };

    let chunks = data.chunks_exact(64);
    let rem = chunks.remainder();
    for chunk in chunks {
        let mut block = [0u8; 64];
        block.copy_from_slice(chunk);
        compress(&block, &mut h0, &mut h1, &mut h2, &mut h3, &mut h4);
    }

    let mut tail = [0u8; 128];
    tail[..rem.len()].copy_from_slice(rem);
    tail[rem.len()] = 0x80;
    let bit_len = (data.len() as u64) * 8;
    let total_tail_len = if rem.len() < 56 { 64 } else { 128 };
    tail[total_tail_len - 8..total_tail_len].copy_from_slice(&bit_len.to_be_bytes());

    let mut block0 = [0u8; 64];
    block0.copy_from_slice(&tail[..64]);
    compress(&block0, &mut h0, &mut h1, &mut h2, &mut h3, &mut h4);

    if total_tail_len == 128 {
        let mut block1 = [0u8; 64];
        block1.copy_from_slice(&tail[64..128]);
        compress(&block1, &mut h0, &mut h1, &mut h2, &mut h3, &mut h4);
    }

    let mut out = [0u8; 20];
    out[0..4].copy_from_slice(&h0.to_be_bytes());
    out[4..8].copy_from_slice(&h1.to_be_bytes());
    out[8..12].copy_from_slice(&h2.to_be_bytes());
    out[12..16].copy_from_slice(&h3.to_be_bytes());
    out[16..20].copy_from_slice(&h4.to_be_bytes());
    out
}

pub fn uuid_v5_format(namespace_bytes: &[u8; 16], name: &[u8]) -> [u8; 36] {
    let mut input = Vec::with_capacity(16 + name.len());
    input.extend_from_slice(namespace_bytes);
    input.extend_from_slice(name);
    let mut hash = sha1_digest(&input);

    // RFC 4122 Version 5 & Variant RFC 4122
    hash[6] = (hash[6] & 0x0f) | 0x50;
    hash[8] = (hash[8] & 0x3f) | 0x80;

    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = [0u8; 36];
    let mut pos = 0usize;
    for i in 0..16 {
        if i == 4 || i == 6 || i == 8 || i == 10 {
            out[pos] = b'-';
            pos += 1;
        }
        out[pos] = HEX[(hash[i] >> 4) as usize];
        out[pos + 1] = HEX[(hash[i] & 0x0f) as usize];
        pos += 2;
    }
    out
}

// ============================================================================
// 3. Extrator Ultrarrápido de Dimensões de Imagem (PNG, GIF, JPEG, WebP)
// ============================================================================

pub fn parse_image_dimensions(data: &[u8]) -> Option<(u32, u32)> {
    // PNG
    if data.len() >= 24 && &data[0..8] == b"\x89PNG\r\n\x1a\n" && &data[12..16] == b"IHDR" {
        let w = u32::from_be_bytes([data[16], data[17], data[18], data[19]]);
        let h = u32::from_be_bytes([data[20], data[21], data[22], data[23]]);
        if w > 0 && h > 0 {
            return Some((w, h));
        }
    }
    // GIF
    if data.len() >= 10 && (&data[0..6] == b"GIF87a" || &data[0..6] == b"GIF89a") {
        let w = u16::from_le_bytes([data[6], data[7]]) as u32;
        let h = u16::from_le_bytes([data[8], data[9]]) as u32;
        if w > 0 && h > 0 {
            return Some((w, h));
        }
    }
    // WebP (RIFF....WEBP)
    if data.len() >= 30 && &data[0..4] == b"RIFF" && &data[8..12] == b"WEBP" {
        let chunk_type = &data[12..16];
        if chunk_type == b"VP8X" {
            let w = 1 + (data[24] as u32 | ((data[25] as u32) << 8) | ((data[26] as u32) << 16));
            let h = 1 + (data[27] as u32 | ((data[28] as u32) << 8) | ((data[29] as u32) << 16));
            return Some((w, h));
        } else if chunk_type == b"VP8L" && data.len() >= 25 {
            let b0 = data[21] as u32;
            let b1 = data[22] as u32;
            let b2 = data[23] as u32;
            let b3 = data[24] as u32;
            let w = 1 + (((b1 & 0x3F) << 8) | b0);
            let h = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6));
            return Some((w, h));
        }
    }
    // JPEG
    if data.len() > 4 && data[0] == 0xFF && data[1] == 0xD8 {
        let mut idx = 2usize;
        while idx + 9 < data.len() {
            if data[idx] != 0xFF {
                idx += 1;
                continue;
            }
            let marker = data[idx + 1];
            if matches!(marker, 0xC0..=0xC3) {
                let h = u16::from_be_bytes([data[idx + 5], data[idx + 6]]) as u32;
                let w = u16::from_be_bytes([data[idx + 7], data[idx + 8]]) as u32;
                if w > 0 && h > 0 {
                    return Some((w, h));
                }
            }
            if idx + 4 > data.len() {
                break;
            }
            let seg_len = u16::from_be_bytes([data[idx + 2], data[idx + 3]]) as usize;
            if seg_len < 2 {
                break;
            }
            idx += 2 + seg_len;
        }
    }
    None
}

// ============================================================================
// 4. Exportações C-ABI (GIL-Free para Python ctypes / PyO3 Hybrid Bridge)
// ============================================================================

#[no_mangle]
pub unsafe extern "C" fn sf_sha256_hex(
    data_ptr: *const u8,
    data_len: usize,
    out_hex_64: *mut u8,
) -> i32 {
    if out_hex_64.is_null() || (data_ptr.is_null() && data_len > 0) {
        return -1;
    }
    let slice = if data_len == 0 {
        &[]
    } else {
        slice::from_raw_parts(data_ptr, data_len)
    };
    let hex = sha256_hex_string(slice);
    let out_slice = slice::from_raw_parts_mut(out_hex_64, 64);
    out_slice.copy_from_slice(hex.as_bytes());
    0
}

#[no_mangle]
pub unsafe extern "C" fn sf_uuid_v5_hex(
    ns_ptr: *const u8,
    name_ptr: *const u8,
    name_len: usize,
    out_uuid_36: *mut u8,
) -> i32 {
    if ns_ptr.is_null() || out_uuid_36.is_null() || (name_ptr.is_null() && name_len > 0) {
        return -1;
    }
    let mut ns = [0u8; 16];
    ns.copy_from_slice(slice::from_raw_parts(ns_ptr, 16));
    let name = if name_len == 0 {
        &[]
    } else {
        slice::from_raw_parts(name_ptr, name_len)
    };
    let formatted = uuid_v5_format(&ns, name);
    let out_slice = slice::from_raw_parts_mut(out_uuid_36, 36);
    out_slice.copy_from_slice(&formatted);
    0
}

#[no_mangle]
pub unsafe extern "C" fn sf_image_dimensions(
    data_ptr: *const u8,
    data_len: usize,
    out_width: *mut u32,
    out_height: *mut u32,
) -> i32 {
    if data_ptr.is_null() || out_width.is_null() || out_height.is_null() {
        return -1;
    }
    let slice = slice::from_raw_parts(data_ptr, data_len);
    if let Some((w, h)) = parse_image_dimensions(slice) {
        *out_width = w;
        *out_height = h;
        0
    } else {
        -1
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_sha256_nist_vectors() {
        assert_eq!(
            sha256_hex_string(b""),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        );
        assert_eq!(
            sha256_hex_string(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }

    #[test]
    fn test_uuid_v5_rfc4122_dns_vector() {
        // Namespace DNS: 6ba7b810-9dad-11d1-80b4-00c04fd430c8
        let ns_dns: [u8; 16] = [
            0x6b, 0xa7, 0xb8, 0x10, 0x9d, 0xad, 0x11, 0xd1,
            0x80, 0xb4, 0x00, 0xc0, 0x4f, 0xd4, 0x30, 0xc8,
        ];
        let u = uuid_v5_format(&ns_dns, b"python.org");
        let s = std::str::from_utf8(&u).unwrap();
        assert_eq!(s, "886313e1-3b8a-5372-9b90-0c9aee199e5d");
    }

    #[test]
    fn test_parse_png_dimensions() {
        let mut png = vec![0x89, b'P', b'N', b'G', 0x0D, 0x0A, 0x1A, 0x0A];
        png.extend_from_slice(&[0, 0, 0, 13]);
        png.extend_from_slice(b"IHDR");
        png.extend_from_slice(&1920u32.to_be_bytes());
        png.extend_from_slice(&1080u32.to_be_bytes());
        assert_eq!(parse_image_dimensions(&png), Some((1920, 1080)));
    }
}
