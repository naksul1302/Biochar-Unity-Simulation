using System;
using System.IO;
using System.Collections;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UI;

[Serializable]
public class DyeFlowUnityDyeAdsorption
{
    public string dye;
    public float inletConcentrationMgL;
    public float outletConcentrationMgL;
    public float removalPercent;
    public float adsorbedLoadKgH;
    public float adsorbedRateMgH;
    public float predictedQeMgG;
    public float workingQeMgG;
}

[Serializable]
public class DyeFlowUnityBed
{
    public string role, material, feedstock;
    public float heightM, zStartM, zEndM, massKg;
    public int flowStage, physicalPositionBottomToTop;
    public DyeFlowUnityDyeAdsorption[] dyeAdsorption;
}

[Serializable]
public class DyeFlowUnityData
{
    public string project, selectedConfiguration, flowDirection;
    public float flowM3H, vesselHeightM, vesselOuterDiameterM;
    public float vesselInnerDiameterM, wallThicknessM;
    public DyeFlowUnityBed[] beds;
}

public class DyeFlowReactorBuilder : MonoBehaviour
{
    [Header("JSON")]
    public string jsonFileName = "DyeFlow_Unity_Design.json";
    public bool buildOnStart = true;
    public bool watchJsonFile = true;

    [Header("Display")]
    public bool showTransparentVessel = true;
    public bool addInletAndOutlet = true;
    public bool showProminentFeedUnit = true;
    public bool showDynamicDashboard = true;
    public bool hideStaticSceneLabels = false;
    public bool frameMainCameraOnBuild = true;

    [Header("Appearance")]
    public Color vesselColour = new Color(0.28f, 0.72f, 0.92f, 0.13f);
    public Color metalColour = new Color(0.34f, 0.43f, 0.54f, 1f);
    public Color waterColour = new Color(0.12f, 0.72f, 1f, 1f);
    [Range(0.5f, 2.5f)] public float feedUnitScale = 1.35f;
    [Range(8, 36)] public int flowParticleCount = 24;
    [Min(0.05f)] public float visualFlowSpeedMps = 0.8f;

    private const string RootName = "DyeFlow_Generated_Reactor";
    private long lastWriteTicks = -1;
    private readonly List<Transform> particles = new List<Transform>();
    private float particleTop, particleBottom;

    private void Start()
    {
        if (buildOnStart) LoadJsonAndBuild();
        if (watchJsonFile) StartCoroutine(WatchJsonFile());
    }

    private void Update()
    {
        float speed = visualFlowSpeedMps;
        float span = particleTop - particleBottom;
        if (span <= 0.01f) return;

        foreach (Transform p in particles)
        {
            if (p == null) continue;
            Vector3 pos = p.localPosition;
            pos.y -= speed * Time.deltaTime;
            if (pos.y < particleBottom) pos.y = particleTop;
            p.localPosition = pos;
        }
    }

    private IEnumerator WatchJsonFile()
    {
        string path = Path.Combine(Application.streamingAssetsPath, jsonFileName);
        while (true)
        {
            // Check for a new Streamlit-generated JSON file every 2 seconds.
            // The reactor is rebuilt only when the file timestamp changes.
            yield return new WaitForSeconds(2f);
            if (!File.Exists(path)) continue;

            long ticks = File.GetLastWriteTimeUtc(path).Ticks;
            if (ticks != lastWriteTicks)
            {
                yield return new WaitForSeconds(0.15f);
                LoadJsonAndBuild();
            }
        }
    }

    [ContextMenu("Load JSON and Rebuild Reactor")]
    public void LoadJsonAndBuild()
    {
        string path = Path.Combine(Application.streamingAssetsPath, jsonFileName);
        if (!File.Exists(path))
        {
            Debug.LogError("DyeFlow: JSON not found: " + path);
            return;
        }

        try
        {
            DyeFlowUnityData data =
                JsonUtility.FromJson<DyeFlowUnityData>(File.ReadAllText(path));

            if (data == null || data.beds == null || data.beds.Length == 0)
            {
                Debug.LogError("DyeFlow: JSON contains no beds.");
                return;
            }

            BuildReactor(data);
            lastWriteTicks = File.GetLastWriteTimeUtc(path).Ticks;
            Debug.Log("DyeFlow: Loaded configuration " + data.selectedConfiguration);
        }
        catch (Exception e)
        {
            Debug.LogError("DyeFlow JSON error: " + e.Message);
        }
    }

    private void BuildReactor(DyeFlowUnityData data)
    {
        Transform old = transform.Find(RootName);
        if (old != null) DestroySafe(old.gameObject);
        particles.Clear();

        GameObject root = new GameObject(RootName);
        root.transform.SetParent(transform, false);

        float h = data.vesselHeightM;
        float od = data.vesselOuterDiameterM;
        float id = data.vesselInnerDiameterM;

        if (h <= 0 || od <= 0 || id <= 0 || id > od)
        {
            Debug.LogError("DyeFlow: Invalid vessel dimensions.");
            DestroySafe(root);
            return;
        }

        float capH = Mathf.Clamp(h * 0.025f, 0.06f, 0.14f);
        float bedD = id * 0.985f;

        MakeCylinder("Bottom_End_Plate", root.transform,
            new Vector3(0, -h * 0.5f, 0), od * 1.08f, capH, metalColour);
        MakeCylinder("Top_End_Plate", root.transform,
            new Vector3(0, h * 0.5f, 0), od * 1.08f, capH, metalColour);

        // Sort by physical elevation; keep Python's actual z-coordinates.
        List<DyeFlowUnityBed> beds = new List<DyeFlowUnityBed>(data.beds);
        beds.Sort((a, b) => a.zStartM.CompareTo(b.zStartM));

        for (int i = 0; i < beds.Count; i++)
        {
            DyeFlowUnityBed bed = beds[i];
            float bedH = bed.zEndM - bed.zStartM;
            if (bedH <= 0)
            {
                Debug.LogWarning("DyeFlow: Invalid bed skipped: " + bed.role);
                continue;
            }

            if (Mathf.Abs(bed.heightM - bedH) > 0.001f)
                Debug.LogWarning("DyeFlow: heightM and z coordinates differ: " + bed.role);

            float centreY = -h * 0.5f + (bed.zStartM + bed.zEndM) * 0.5f;
            MakeCylinder("Stage_" + bed.flowStage + "_" + SafeName(bed.role),
                root.transform, new Vector3(0, centreY, 0),
                bedD, bedH, GetBedColour(bed));

            if (i < beds.Count - 1)
            {
                float gap = beds[i + 1].zStartM - bed.zEndM;
                if (gap > 0.015f)
                {
                    float y = -h * 0.5f + bed.zEndM + Mathf.Min(gap * 0.5f, 0.025f);
                    MakeCylinder("Bed_Separator_" + i, root.transform,
                        new Vector3(0, y, 0), bedD * 1.005f,
                        Mathf.Min(0.035f, gap * 0.5f), metalColour);
                }
            }
        }

        if (showTransparentVessel)
        {
            GameObject shell = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            shell.name = "Transparent_Vessel_Wall";
            shell.transform.SetParent(root.transform, false);
            shell.transform.localPosition = Vector3.zero;
            shell.transform.localScale = new Vector3(od, h * 0.5f, od);
            Renderer r = shell.GetComponent<Renderer>();
            r.material = MakeMaterial(vesselColour, true);
            r.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
            r.receiveShadows = false;
            Collider c = shell.GetComponent<Collider>();
            if (c != null) DestroySafe(c);
        }

        if (addInletAndOutlet) BuildPipes(root.transform, h, od);
        if (showProminentFeedUnit) BuildProminentFeedUnit(root.transform, h, od, id);
        BuildFlowParticles(root.transform, h, id);
        BuildEngineeringGuides(root.transform, data, h, od);

        if (showDynamicDashboard) CreateDashboard(root.transform, data);
        if (hideStaticSceneLabels) HideOldLabels(root.transform);
        if (frameMainCameraOnBuild) FrameCamera(h, od);
    }

    private void BuildPipes(Transform parent, float h, float od)
    {
        float d = od * 0.12f;
        float pipeH = Mathf.Clamp(h * 0.12f, 0.25f, 0.55f);
        float end = h * 0.5f;

        MakeCylinder("Inlet_Pipe", parent, new Vector3(0, end + pipeH * 0.5f, 0),
            d, pipeH, new Color(0.20f, 0.48f, 0.70f));
        MakeCylinder("Outlet_Pipe", parent, new Vector3(0, -end - pipeH * 0.5f, 0),
            d, pipeH, new Color(0.12f, 0.68f, 0.70f));

        MakeCylinder("Inlet_Collar", parent, new Vector3(0, end + 0.015f, 0),
            d * 1.35f, 0.045f, metalColour);
        MakeCylinder("Outlet_Collar", parent, new Vector3(0, -end - 0.015f, 0),
            d * 1.35f, 0.045f, metalColour);
    }

    private void BuildProminentFeedUnit(Transform parent, float h, float od, float id)
    {
        // Prominent, clearly proportioned secondary feed & circulation unit to the right of the reactor
        float xPos = od * 1.45f * feedUnitScale;
        float unitHeight = Mathf.Max(h * 0.45f, 0.90f) * feedUnitScale;
        float unitDiameter = Mathf.Clamp(id * 0.38f, 0.16f, 0.30f) * feedUnitScale;

        GameObject feedGroup = new GameObject("Prominent_Feed_Flow_Unit");
        feedGroup.transform.SetParent(parent, false);
        feedGroup.transform.localPosition = new Vector3(xPos, 0f, 0f);

        MakeCylinder("Feed_Column_Body", feedGroup.transform, Vector3.zero,
            unitDiameter, unitHeight, new Color(0.16f, 0.66f, 0.96f, 0.42f));

        float capThick = Mathf.Max(0.045f, unitHeight * 0.055f);
        MakeCylinder("Feed_Top_Cap", feedGroup.transform,
            new Vector3(0f, unitHeight * 0.5f, 0f), unitDiameter * 1.14f, capThick, metalColour);
        MakeCylinder("Feed_Bottom_Cap", feedGroup.transform,
            new Vector3(0f, -unitHeight * 0.5f, 0f), unitDiameter * 1.14f, capThick, metalColour);

        // Horizontal transfer line linking the secondary unit to the reactor
        float bridgeLen = Mathf.Abs(xPos) - od * 0.5f;
        if (bridgeLen > 0.02f)
        {
            GameObject bridge = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            bridge.name = "Feed_Transfer_Line";
            bridge.transform.SetParent(feedGroup.transform, false);
            bridge.transform.localRotation = Quaternion.Euler(0f, 0f, 90f);
            bridge.transform.localPosition = new Vector3(-bridgeLen * 0.5f, unitHeight * 0.25f, 0f);
            bridge.transform.localScale = new Vector3(
                unitDiameter * 0.24f, bridgeLen * 0.5f, unitDiameter * 0.24f);
            bridge.GetComponent<Renderer>().material = MakeMaterial(new Color(0.20f, 0.75f, 0.98f), false);
            Collider c = bridge.GetComponent<Collider>();
            if (c != null) DestroySafe(c);
        }
    }

    private void BuildEngineeringGuides(Transform parent, DyeFlowUnityData data, float h, float od)
    {
        float x = od * 0.78f;
        float yBottom = -h * 0.5f;
        MakeCylinder("Engineering_Elevation_Ruler", parent,
            new Vector3(x, 0f, 0f), 0.009f, h, new Color(0.72f, 0.82f, 0.94f, 0.85f));

        List<float> elevations = new List<float> { 0f, h };
        foreach (DyeFlowUnityBed bed in data.beds)
        {
            elevations.Add(bed.zStartM);
            elevations.Add(bed.zEndM);
        }

        int tick = 0;
        foreach (float z in elevations)
        {
            float y = yBottom + z;
            GameObject mark = GameObject.CreatePrimitive(PrimitiveType.Cube);
            mark.name = "Engineering_Elevation_Tick_" + (++tick);
            mark.transform.SetParent(parent, false);
            mark.transform.localPosition = new Vector3(x, y, 0f);
            mark.transform.localScale = new Vector3(0.13f, 0.012f, 0.012f);
            Renderer renderer = mark.GetComponent<Renderer>();
            renderer.material = MakeMaterial(new Color(0.70f, 0.82f, 0.96f), false);
            Collider collider = mark.GetComponent<Collider>();
            if (collider != null) DestroySafe(collider);
        }
    }

    private void BuildFlowParticles(Transform parent, float h, float id)
    {
        particleTop = h * 0.5f + 0.18f;
        particleBottom = -h * 0.5f - 0.18f;
        int count = Mathf.Max(4, flowParticleCount);
        float size = Mathf.Clamp(id * 0.075f, 0.028f, 0.045f);

        for (int i = 0; i < count; i++)
        {
            GameObject p = GameObject.CreatePrimitive(PrimitiveType.Sphere);
            p.name = "Animated_Water_Particle_" + (i + 1);
            p.transform.SetParent(parent, false);
            p.transform.localScale = Vector3.one * size;
            float t = (float)i / count;
            int lane = i % 3;
            float laneOffset = (lane - 1) * id * 0.19f;
            p.transform.localPosition = new Vector3(
                laneOffset,
                Mathf.Lerp(particleTop, particleBottom, t),
                (lane == 1 ? id * 0.12f : -id * 0.12f));

            Renderer r = p.GetComponent<Renderer>();
            r.material = MakeMaterial(waterColour, false);
            if (r.material.HasProperty("_EmissionColor"))
            {
                r.material.EnableKeyword("_EMISSION");
                r.material.SetColor("_EmissionColor", waterColour * 1.8f);
            }
            r.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
            r.receiveShadows = false;
            Collider c = p.GetComponent<Collider>();
            if (c != null) DestroySafe(c);
            particles.Add(p.transform);
        }
    }

    private Color GetBedColour(DyeFlowUnityBed bed)
    {
        switch (bed.role)
        {
            case "Congo Red": return new Color(0.65f, 0.48f, 0.92f);
            case "Methylene Blue": return new Color(0.25f, 0.58f, 0.95f);
            case "Reactive Black 5": return new Color(0.20f, 0.75f, 0.55f);
            default: return new Color(0.48f, 0.58f, 0.70f);
        }
    }

    private void CreateDashboard(Transform parent, DyeFlowUnityData data)
    {
        GameObject canvasGO = new GameObject("DyeFlow_Dashboard_Canvas");
        canvasGO.transform.SetParent(parent, false);
        Canvas canvas = canvasGO.AddComponent<Canvas>();
        canvas.renderMode = RenderMode.ScreenSpaceOverlay;
        canvas.sortingOrder = 100;

        CanvasScaler scaler = canvasGO.AddComponent<CanvasScaler>();
        scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
        scaler.referenceResolution = new Vector2(1920, 1080);
        scaler.matchWidthOrHeight = 0.5f;
        canvasGO.AddComponent<GraphicRaycaster>();

        GameObject panel = new GameObject("Dashboard_Panel");
        panel.transform.SetParent(canvasGO.transform, false);
        panel.AddComponent<Image>().color = new Color(0.035f, 0.065f, 0.11f, 0.94f);

        RectTransform pr = panel.GetComponent<RectTransform>();
        pr.anchorMin = pr.anchorMax = new Vector2(1, 1);
        pr.pivot = new Vector2(1, 1);
        pr.anchoredPosition = new Vector2(-28, -28);
        pr.sizeDelta = new Vector2(820, 920);

        List<DyeFlowUnityBed> ordered = new List<DyeFlowUnityBed>(data.beds);
        ordered.Sort((a, b) => a.flowStage.CompareTo(b.flowStage));

        float totalPackedH = 0f;
        float totalMassKg = 0f;
        foreach (DyeFlowUnityBed b in ordered)
        {
            totalPackedH += Mathf.Max(0f, b.zEndM - b.zStartM);
            totalMassKg += Mathf.Max(0f, b.massKg);
        }

        string body =
            "DYEFLOW  |  PACKED-BED REACTOR\n" +
            "PYTHON-CALCULATED ENGINEERING MODEL\n" +
            "CONFIGURATION  " + data.selectedConfiguration + "\n" +
            "FLOW RATE       " + data.flowM3H.ToString("F2") + " m3/h\n" +
            "DIRECTION       " + data.flowDirection + "\n" +
            "VESSEL          " + data.vesselHeightM.ToString("F2") +
            " m H  x  " + data.vesselInnerDiameterM.ToString("F2") + " m ID\n" +
            "OUTER DIAMETER  " + data.vesselOuterDiameterM.ToString("F3") + " m\n" +
            "PACKED / MASS   " + totalPackedH.ToString("F3") +
            " m  |  " + totalMassKg.ToString("F1") + " kg\n" +
            "----------------------------------------\n" +
            "MEDIA BEDS  |  TOP TO BOTTOM\n";

        foreach (DyeFlowUnityBed bed in ordered)
        {
            float actualH = bed.zEndM - bed.zStartM;
            body += "\nSTAGE " + bed.flowStage + "  |  " + bed.role + "\n" +
                    bed.material + " - " + bed.feedstock + "\n" +
                    "Height: " + actualH.ToString("F3") +
                    " m    Mass: " + bed.massKg.ToString("F1") + " kg\n";

            if (bed.dyeAdsorption != null && bed.dyeAdsorption.Length > 0)
            {
                body += "DYE ADSORPTION (PYTHON MODEL)\n";
                foreach (DyeFlowUnityDyeAdsorption dyeData in bed.dyeAdsorption)
                {
                    if (dyeData == null) continue;

                    body += dyeData.dye + ": " +
                            dyeData.adsorbedRateMgH.ToString("F2") + " mg/h adsorbed | " +
                            "qe " + dyeData.predictedQeMgG.ToString("F2") + " mg/g | " +
                            dyeData.removalPercent.ToString("F2") + "% removal\n" +
                            "  In: " + dyeData.inletConcentrationMgL.ToString("F2") +
                            " mg/L  ->  Out: " +
                            dyeData.outletConcentrationMgL.ToString("F2") + " mg/L\n";
                }
            }
            else
            {
                body += "Dye adsorption values not supplied in JSON.\n";
            }
        }

        body += "\n----------------------------------------\n" +
                "Side unit: feed & flow layout. Blue markers show illustrative downflow.";

        GameObject textGO = new GameObject("Dashboard_Text");
        textGO.transform.SetParent(panel.transform, false);
        Text txt = textGO.AddComponent<Text>();
        txt.font = Resources.GetBuiltinResource<Font>("LegacyRuntime.ttf");
        if (txt.font == null) txt.font = Resources.GetBuiltinResource<Font>("Arial.ttf");
        txt.fontSize = 20;
        txt.lineSpacing = 1.08f;
        txt.color = new Color(0.91f, 0.95f, 1f);
        txt.alignment = TextAnchor.UpperLeft;
        txt.horizontalOverflow = HorizontalWrapMode.Wrap;
        txt.verticalOverflow = VerticalWrapMode.Overflow;
        txt.text = body;

        RectTransform tr = textGO.GetComponent<RectTransform>();
        tr.anchorMin = Vector2.zero;
        tr.anchorMax = Vector2.one;
        tr.offsetMin = new Vector2(30, 26);
        tr.offsetMax = new Vector2(-30, -26);
    }

    private void FrameCamera(float h, float diameter)
    {
        Camera cam = Camera.main;
        if (cam == null)
        {
            Debug.LogWarning("DyeFlow: Main Camera not found.");
            return;
        }

        Vector3 centre = transform.position;
        Vector3 direction = new Vector3(1f, 0.18f, -1f).normalized;
        float distance = Mathf.Max(h * 2f, diameter * 5.5f);

        cam.transform.position = centre + direction * distance;
        cam.transform.LookAt(centre);
        cam.fieldOfView = 34f;
        cam.nearClipPlane = 0.03f;
        cam.farClipPlane = distance + h * 4f;
        cam.clearFlags = CameraClearFlags.SolidColor;
        cam.backgroundColor = new Color(0.035f, 0.055f, 0.09f);
    }

    private void HideOldLabels(Transform generated)
    {
        TextMesh[] labels = FindObjectsOfType<TextMesh>(true);
        foreach (TextMesh label in labels)
            if (label != null && !label.transform.IsChildOf(generated))
                label.gameObject.SetActive(false);
    }

    private void MakeCylinder(string objectName, Transform parent,
        Vector3 localPosition, float diameter, float height, Color colour)
    {
        GameObject part = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
        part.name = objectName;
        part.transform.SetParent(parent, false);
        part.transform.localPosition = localPosition;
        part.transform.localScale = new Vector3(diameter, height * 0.5f, diameter);
        part.GetComponent<Renderer>().material = MakeMaterial(colour, false);
    }

    private Material MakeMaterial(Color colour, bool transparent)
    {
        Shader shader = Shader.Find("Universal Render Pipeline/Lit");
        if (shader == null) shader = Shader.Find("Standard");
        if (shader == null) shader = Shader.Find("Sprites/Default");

        Material mat = new Material(shader);
        mat.color = colour;

        if (transparent)
        {
            if (mat.HasProperty("_Surface")) mat.SetFloat("_Surface", 1f);
            if (mat.HasProperty("_Blend")) mat.SetFloat("_Blend", 0f);
            if (mat.HasProperty("_SrcBlend"))
                mat.SetInt("_SrcBlend", (int)UnityEngine.Rendering.BlendMode.SrcAlpha);
            if (mat.HasProperty("_DstBlend"))
                mat.SetInt("_DstBlend", (int)UnityEngine.Rendering.BlendMode.OneMinusSrcAlpha);
            if (mat.HasProperty("_ZWrite")) mat.SetInt("_ZWrite", 0);
            mat.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
            mat.renderQueue = 3000;

            if (mat.HasProperty("_Mode"))
            {
                mat.SetFloat("_Mode", 3f);
                mat.SetInt("_ZWrite", 0);
                mat.EnableKeyword("_ALPHABLEND_ON");
            }
        }
        return mat;
    }

    private string SafeName(string value)
    {
        if (string.IsNullOrEmpty(value)) return "UnnamedBed";
        foreach (char c in Path.GetInvalidFileNameChars())
            value = value.Replace(c, '_');
        return value.Replace(" ", "_");
    }

    private void DestroySafe(UnityEngine.Object obj)
    {
        if (obj == null) return;
        if (Application.isPlaying) Destroy(obj);
        else DestroyImmediate(obj);
    }
}
