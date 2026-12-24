package main

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"sort"
	"strconv"
	"time"
)

// DispElem is one drawn element on the OLED button-layout screen: a button, a direction
// pad button, a GPIO-pin button, a hall-effect button, a lever, or a decorative shape.
// The field names and ranges mirror GP2040-CE's own GPButtonParameters exactly, so an
// element read from the controller can be packed straight back the same way.
type DispElem struct {
	ID         string `json:"id"`
	Side       string `json:"side"` // "A" (left half) or "B" (right half)
	Type       int    `json:"type"`
	X1         int    `json:"x1"`
	Y1         int    `json:"y1"`
	X2         int    `json:"x2"`
	Y2         int    `json:"y2"`
	Stroke     int    `json:"stroke"`
	Fill       int    `json:"fill"`
	Value      int    `json:"value"`
	Shape      int    `json:"shape"`
	AngleStart int    `json:"angleStart"`
	AngleEnd   int    `json:"angleEnd"`
	Closed     int    `json:"closed"`
}

// GPElement values (proto/enums.proto GPElement). Only BtnButton, DirButton, PinButton
// and HEButton take a freely assignable input; Lever and Shape are decorative.
const (
	gpElementBtnButton = 2
	gpElementDirButton = 3
	gpElementPinButton = 4
	gpElementLever     = 5
	gpElementShape     = 8
	gpElementHEButton  = 9
)

// GPShape_Type values (proto/enums.proto GPShape_Type).
const (
	gpShapeEllipse = 0
	gpShapeSquare  = 1
	gpShapePill    = 5
)

const customLayoutElementBytes = 12
const customLayoutMaxBytes = 288 // nanopb max_size on customLayoutA/B
const customLayoutMaxElements = customLayoutMaxBytes / customLayoutElementBytes

// BUTTON_LAYOUT_CUSTOM_DEFINED_A / _B (proto/enums.proto ButtonLayout / ButtonLayoutRight).
// Saving always switches both sides into this mode: it is the only mode the firmware
// draws from the saved element bytes rather than a name baked into the firmware itself.
const buttonLayoutCustomDefinedA = 42
const buttonLayoutCustomDefinedB = 48

type rawElement struct {
	ElementType int `json:"elementType"`
	Parameters  struct {
		X1, Y1, X2, Y2               int
		Stroke, Fill, Value, Shape   int
		AngleStart, AngleEnd, Closed int
	} `json:"parameters"`
}

type layoutsResp struct {
	DisplayLayouts struct {
		ButtonLayoutID      int                   `json:"buttonLayoutId"`
		ButtonLayout        map[string]rawElement `json:"buttonLayout"`
		ButtonLayoutRightID int                   `json:"buttonLayoutRightId"`
		ButtonLayoutRight   map[string]rawElement `json:"buttonLayoutRight"`
	} `json:"displayLayouts"`
}

func sortedElems(m map[string]rawElement, side string) []DispElem {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	sort.Slice(keys, func(i, j int) bool {
		a, _ := strconv.Atoi(keys[i])
		b, _ := strconv.Atoi(keys[j])
		return a < b
	})
	out := make([]DispElem, 0, len(keys))
	for i, k := range keys {
		r := m[k]
		p := r.Parameters
		out = append(out, DispElem{
			ID: side + strconv.Itoa(i), Side: side, Type: r.ElementType,
			X1: p.X1, Y1: p.Y1, X2: p.X2, Y2: p.Y2,
			Stroke: p.Stroke, Fill: p.Fill, Value: p.Value, Shape: p.Shape,
			AngleStart: p.AngleStart, AngleEnd: p.AngleEnd, Closed: p.Closed,
		})
	}
	return out
}

// DisplayData is what the UI needs to show and edit the OLED's button picture.
type DisplayData struct {
	Supported bool       `json:"supported"` // false on firmware older than v0.8.0 (no customLayoutA/B)
	ElementsA []DispElem `json:"elementsA"`
	ElementsB []DispElem `json:"elementsB"`
	Pins      []PinInfo  `json:"pins"` // assigned GPIO pins, for "show this exact pin" elements
}

// PinInfo is one GPIO pin that already does something in the pin mapping, so the editor
// can offer it by name instead of a bare number.
type PinInfo struct {
	Pin    int    `json:"pin"`
	Action string `json:"action"`
}

// gpioActionNames covers the GpioAction values (proto/enums.proto) worth showing a short
// name for; anything else just shows as a plain pin number.
var gpioActionNames = map[int]string{
	1: "Up", 2: "Down", 3: "Left", 4: "Right",
	5: "B1", 6: "B2", 7: "B3", 8: "B4", 9: "L1", 10: "R1", 11: "L2", 12: "R2",
	13: "S1", 14: "S2", 15: "A1", 16: "A2", 17: "L3", 18: "R3", 19: "Fn",
	41: "A3", 42: "A4",
}

// assignedPins returns the GPIO pins that already do something (a button, direction, or
// similar) according to the pin mapping, named where a name is known. Shared by the
// screen-layout and LED-color editors, which both let you target a pin by name.
func assignedPins(ctx context.Context) []PinInfo {
	var pins []PinInfo
	pm, err := getObj(ctx, "/api/getPinMappings")
	if err != nil {
		return pins
	}
	for i := 0; i < 30; i++ {
		v, ok := pm[fmt.Sprintf("pin%02d", i)]
		if !ok {
			continue
		}
		m, _ := v.(obj)
		act, _ := m["action"].(float64)
		if act == 0 || act == -5 || act == -10 { // addon-owned, reserved, or unset
			continue
		}
		name := gpioActionNames[int(act)]
		if name == "" {
			name = "assigned"
		}
		pins = append(pins, PinInfo{Pin: i, Action: name})
	}
	return pins
}

// loadDisplay reads the controller's current, already-computed OLED picture (whichever
// layout is active, named or custom) so the editor always starts from what the screen
// really shows right now, plus the list of GPIO pins already doing something, so a
// "show this physical pin" element can be labelled instead of just numbered.
func loadDisplay(ctx context.Context) (*DisplayData, error) {
	b, err := boardGet(ctx, "/api/getButtonLayouts", 10*time.Second)
	if err != nil {
		return nil, errors.New("could not read the current screen layout from the controller")
	}
	var lr layoutsResp
	if json.Unmarshal(b, &lr) != nil {
		return nil, errors.New("could not read the current screen layout from the controller")
	}
	opts, err := getObj(ctx, "/api/getDisplayOptions")
	if err != nil {
		return nil, err
	}
	_, supported := opts["customLayoutA"]
	pins := assignedPins(ctx)
	return &DisplayData{
		Supported: supported,
		ElementsA: sortedElems(lr.DisplayLayouts.ButtonLayout, "A"),
		ElementsB: sortedElems(lr.DisplayLayouts.ButtonLayoutRight, "B"),
		Pins:      pins,
	}, nil
}

func packElement(e DispElem) [customLayoutElementBytes]byte {
	var b [customLayoutElementBytes]byte
	b[0] = byte(e.Type)
	b[1] = byte(clampByte(e.X1))
	b[2] = byte(clampByte(e.Y1))
	b[3] = byte(clampByte(e.X2))
	b[4] = byte(clampByte(e.Y2))
	b[5] = byte(e.Stroke&0x01) | byte((e.Fill&0x03)<<1) | byte((e.Shape&0x07)<<3) | byte((e.Closed&0x01)<<6)
	b[6] = byte(e.Value & 0xFF)
	b[7] = byte((e.Value >> 8) & 0xFF)
	b[8] = byte(e.AngleStart & 0xFF)
	b[9] = byte((e.AngleStart >> 8) & 0xFF)
	b[10] = byte(e.AngleEnd & 0xFF)
	b[11] = byte((e.AngleEnd >> 8) & 0xFF)
	return b
}

func clampByte(v int) int {
	if v < 0 {
		return 0
	}
	if v > 255 {
		return 255
	}
	return v
}

// encodeLayout packs elements into the same base64 the real firmware decodes in
// LayoutManager::drawCustomDefined, dropping anything past the 288-byte limit.
func encodeLayout(elems []DispElem) string {
	buf := make([]byte, 0, len(elems)*customLayoutElementBytes)
	for _, e := range elems {
		if len(buf)+customLayoutElementBytes > customLayoutMaxBytes {
			break
		}
		p := packElement(e)
		buf = append(buf, p[:]...)
	}
	return base64.StdEncoding.EncodeToString(buf)
}

// elemsFromAny converts the JS-side element array (sent back as part of the "displaysave"
// action) into DispElem. Unknown/missing numeric fields default to 0.
func elemsFromAny(v any) []DispElem {
	list, _ := v.([]any)
	out := make([]DispElem, 0, len(list))
	num := func(m map[string]any, k string) int {
		f, _ := m[k].(float64)
		return int(f)
	}
	for _, it := range list {
		m, ok := it.(map[string]any)
		if !ok {
			continue
		}
		side, _ := m["side"].(string)
		id, _ := m["id"].(string)
		out = append(out, DispElem{
			ID: id, Side: side, Type: num(m, "type"),
			X1: num(m, "x1"), Y1: num(m, "y1"), X2: num(m, "x2"), Y2: num(m, "y2"),
			Stroke: num(m, "stroke"), Fill: num(m, "fill"), Value: num(m, "value"), Shape: num(m, "shape"),
			AngleStart: num(m, "angleStart"), AngleEnd: num(m, "angleEnd"), Closed: num(m, "closed"),
		})
	}
	return out
}

// saveDisplayLayout writes both sides' pictures back, switching the controller into
// "custom defined" mode (the only mode the firmware draws from saved bytes rather than
// a name baked into the firmware). It reads the controller's full current display
// settings first and only changes the layout fields, so nothing else (splash, saver,
// contrast...) is touched.
func saveDisplayLayout(ctx context.Context, elemsA, elemsB []DispElem) error {
	if len(elemsA) > customLayoutMaxElements || len(elemsB) > customLayoutMaxElements {
		return errors.New("that is more buttons than the screen can hold")
	}
	doc, err := getObj(ctx, "/api/getDisplayOptions")
	if err != nil {
		return err
	}
	if _, ok := doc["customLayoutA"]; !ok {
		return errors.New("this controller's firmware is too old for a custom screen layout; update to v0.8.0 or newer first")
	}
	doc["buttonLayout"] = buttonLayoutCustomDefinedA
	doc["buttonLayoutRight"] = buttonLayoutCustomDefinedB
	doc["customLayoutA"] = encodeLayout(elemsA)
	doc["customLayoutB"] = encodeLayout(elemsB)
	return boardPost(ctx, "/api/setDisplayOptions", doc)
}
