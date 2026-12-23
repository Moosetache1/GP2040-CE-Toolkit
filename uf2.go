package main

import (
	"encoding/binary"
	"errors"
	"fmt"
)

const (
	famRP2040   = 0xe48bff56
	famRP2350   = 0xe48bff59
	famAbsolute = 0xe48bff57
	cfgStart    = 0x101F8000 // the 32 KB where GP2040-CE keeps the user's settings
	cfgEnd      = 0x10200000
)

type uf2Info struct {
	Family          uint32
	Blocks          int
	TouchesSettings bool
}

func (u uf2Info) Chip() string {
	if u.Family == famRP2350 {
		return "RP2350"
	}
	return "RP2040"
}

// checkUF2 makes sure a file really is complete firmware for one of the chips we support.
func checkUF2(b []byte) (uf2Info, error) {
	var in uf2Info
	if len(b) == 0 || len(b)%512 != 0 {
		return in, errors.New("the firmware file is incomplete")
	}
	le := binary.LittleEndian
	seen := map[uint32]bool{}
	var want uint32
	for o := 0; o < len(b); o += 512 {
		k := b[o : o+512]
		if le.Uint32(k) != 0x0A324655 || le.Uint32(k[4:]) != 0x9E5D5157 || le.Uint32(k[508:]) != 0x0AB16F30 {
			return in, fmt.Errorf("the firmware file is damaged at block %d", o/512)
		}
		flags, addr, size := le.Uint32(k[8:]), le.Uint32(k[12:]), le.Uint32(k[16:])
		if flags&1 != 0 {
			continue
		}
		fam := le.Uint32(k[28:])
		if flags&0x2000 == 0 {
			return in, errors.New("the firmware file does not say which chip it is for")
		}
		if fam == famAbsolute {
			continue
		}
		if fam != famRP2040 && fam != famRP2350 {
			return in, fmt.Errorf("the firmware file is for a different chip (%#x)", fam)
		}
		if in.Family == 0 {
			in.Family, want = fam, le.Uint32(k[24:])
		} else if in.Family != fam {
			return in, errors.New("the firmware file mixes two chips")
		}
		seen[le.Uint32(k[20:])] = true
		if addr < cfgEnd && addr+size > cfgStart {
			in.TouchesSettings = true
		}
	}
	in.Blocks = len(seen)
	if in.Family == 0 || uint32(len(seen)) != want {
		return in, fmt.Errorf("the firmware file is missing pieces (%d of %d)", len(seen), want)
	}
	return in, nil
}
