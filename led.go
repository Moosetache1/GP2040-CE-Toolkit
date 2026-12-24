package main

import (
	"context"
	"errors"
)

// LedProfile is one of the controller's (up to 4) LED animation profiles, just the parts
// the color editor needs: its per-GPIO-pin static colors. Everything else about the
// profile (effects, speeds, rainbow toggles) is read and written back unchanged.
type LedProfile struct {
	Enabled    bool  `json:"enabled"`
	NotPressed []int `json:"notPressed"` // color per GPIO pin, not currently held
	Pressed    []int `json:"pressed"`    // color per GPIO pin, while held
}

// LedData is what the UI needs to show and edit per-button LED colors.
type LedData struct {
	Supported   bool         `json:"supported"` // false when no LED data pin is configured
	BaseProfile int          `json:"baseProfile"`
	Profiles    []LedProfile `json:"profiles"`
	Pins        []PinInfo    `json:"pins"`
}

func intsFrom(v any) []int {
	list, _ := v.([]any)
	out := make([]int, len(list))
	for i, x := range list {
		f, _ := x.(float64)
		out[i] = int(f)
	}
	return out
}

// loadLed reads the controller's LED setup: whether addressable LEDs are configured at
// all, the per-pin colors of each animation profile, and the assigned pins so the editor
// can label each color by the button it belongs to.
func loadLed(ctx context.Context) (*LedData, error) {
	lo, err := getObj(ctx, "/api/getLedOptions")
	if err != nil {
		return nil, errors.New("could not read the LED settings from the controller")
	}
	dataPin, _ := lo["dataPin"].(float64)
	if dataPin < 0 {
		return &LedData{Supported: false}, nil
	}
	ao, err := getObj(ctx, "/api/getAnimationProtoOptions")
	if err != nil {
		return nil, errors.New("could not read the LED colors from the controller")
	}
	anim, _ := ao["AnimationOptions"].(obj)
	base, _ := anim["baseProfileIndex"].(float64)
	rawProfiles, _ := anim["profiles"].([]any)
	profiles := make([]LedProfile, 0, len(rawProfiles))
	for _, rp := range rawProfiles {
		p, _ := rp.(obj)
		enabled, _ := p["bEnabled"].(float64)
		profiles = append(profiles, LedProfile{
			Enabled:    enabled != 0,
			NotPressed: intsFrom(p["notPressedStaticColors"]),
			Pressed:    intsFrom(p["pressedStaticColors"]),
		})
	}
	return &LedData{
		Supported:   true,
		BaseProfile: int(base),
		Profiles:    profiles,
		Pins:        assignedPins(ctx),
	}, nil
}

// saveLedColors writes one profile's per-pin colors back, leaving every other profile and
// every other LED setting (effects, speeds, brightness...) exactly as the controller has
// them, by reading the full set first and changing only the two color arrays.
func saveLedColors(ctx context.Context, profileIndex int, notPressed, pressed []int) error {
	ao, err := getObj(ctx, "/api/getAnimationProtoOptions")
	if err != nil {
		return err
	}
	anim, ok := ao["AnimationOptions"].(obj)
	if !ok {
		return errors.New("could not read the controller's LED settings")
	}
	rawProfiles, _ := anim["profiles"].([]any)
	if profileIndex < 0 || profileIndex >= len(rawProfiles) {
		return errors.New("that profile does not exist on this controller")
	}
	p, ok := rawProfiles[profileIndex].(obj)
	if !ok {
		return errors.New("could not read that profile")
	}
	p["notPressedStaticColors"] = notPressed
	p["pressedStaticColors"] = pressed
	return boardPost(ctx, "/api/setAnimationProtoOptions", ao)
}
