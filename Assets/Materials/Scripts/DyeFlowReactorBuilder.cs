using UnityEngine;

/// <summary>
/// Builds a simple, clearly separated three-layer DyeFlow packed-bed reactor.
/// Attach this component to an empty GameObject at the reactor's desired centre.
/// The generated geometry is placed as child objects and can be edited in the
/// Unity Hierarchy. This is a visual model, not a CFD or adsorption solver.
/// </summary>
[DisallowMultipleComponent]
public class DyeFlowReactorBuilder : MonoBehaviour
{
    [Header("Reactor dimensions (Unity units)")]
    [Min(0.2f)] public float vesselHeight = 6.0f;
    [Min(0.2f)] public float vesselDiameter = 1.8f;
    [Min(0.02f)] public float wallThickness = 0.06f;
    [Min(0.05f)] public float layerGap = 0.12f;

    [Header("Build options")]
    public bool buildOnStart = true;
    public bool rebuildOnPlay = false;
    public bool showTransparentVessel = true;
    public bool addInletAndOutlet = true;

    [Header("Layer colours")]
    public Color wattleColour = new Color(0.45f, 0.22f, 0.10f);
    public Color coconutColour = new Color(0.16f, 0.20f, 0.24f);
    public Color rapeseedColour = new Color(0.72f, 0.48f, 0.22f);
    public Color vesselColour = new Color(0.35f, 0.80f, 0.95f, 0.22f);
    public Color endCapColour = new Color(0.18f, 0.35f, 0.48f);

    private const string GeneratedRootName = "DyeFlow_Generated_Reactor";

    private void Start()
    {
        if (buildOnStart)
            BuildReactor();
    }

    [ContextMenu("Build / Rebuild DyeFlow Reactor")]
    public void BuildReactor()
    {
        Transform old = transform.Find(GeneratedRootName);
        if (old != null)
        {
            if (Application.isPlaying) Destroy(old.gameObject);
            else DestroyImmediate(old.gameObject);
        }

        GameObject generated = new GameObject(GeneratedRootName);
        generated.transform.SetParent(transform, false);

        float radius = vesselDiameter * 0.5f;
        float innerRadius = Mathf.Max(0.1f, radius - wallThickness);
        float capHeight = 0.18f;
        float usableHeight = vesselHeight - 2f * capHeight;
        float eachLayerHeight = (usableHeight - 2f * layerGap) / 3f;

        // Bottom and top end plates.
        MakeCylinder("Bottom_End_Plate", generated.transform,
            new Vector3(0f, -vesselHeight * 0.5f, 0f),
            vesselDiameter * 1.08f, capHeight, endCapColour);
        MakeCylinder("Top_End_Plate", generated.transform,
            new Vector3(0f, vesselHeight * 0.5f, 0f),
            vesselDiameter * 1.08f, capHeight, endCapColour);

        // Three sequential media beds: top to bottom follows the process flow.
        float topY = vesselHeight * 0.5f - capHeight;
        float y1 = topY - eachLayerHeight * 0.5f;
        float y2 = topY - eachLayerHeight - layerGap - eachLayerHeight * 0.5f;
        float y3 = topY - 2f * (eachLayerHeight + layerGap) - eachLayerHeight * 0.5f;

        MakeCylinder("Layer_1_AlCl3_Modified_Wattle_Bark", generated.transform,
            new Vector3(0f, y1, 0f), innerRadius * 1.82f, eachLayerHeight, wattleColour);
        MakeCylinder("Layer_2_Coconut_Shell_Biochar", generated.transform,
            new Vector3(0f, y2, 0f), innerRadius * 1.82f, eachLayerHeight, coconutColour);
        MakeCylinder("Layer_3_Rapeseed_Residue_Biochar", generated.transform,
            new Vector3(0f, y3, 0f), innerRadius * 1.82f, eachLayerHeight, rapeseedColour);

        // Small separator/support rings between media beds.
        MakeCylinder("Support_Ring_1", generated.transform,
            new Vector3(0f, (y1 + y2) * 0.5f, 0f), innerRadius * 1.9f, 0.07f, endCapColour);
        MakeCylinder("Support_Ring_2", generated.transform,
            new Vector3(0f, (y2 + y3) * 0.5f, 0f), innerRadius * 1.9f, 0.07f, endCapColour);

        if (showTransparentVessel)
        {
            // A transparent outer shell; disable its collider to avoid blocking selection.
            GameObject shell = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            shell.name = "Transparent_Vessel_Wall";
            shell.transform.SetParent(generated.transform, false);
            shell.transform.localPosition = Vector3.zero;
            shell.transform.localScale = new Vector3(vesselDiameter, vesselHeight, vesselDiameter);
            Renderer renderer = shell.GetComponent<Renderer>();
            renderer.material = MakeMaterial(vesselColour, true);
            Collider collider = shell.GetComponent<Collider>();
            if (collider != null) DestroyObjectSafe(collider);
        }

        if (addInletAndOutlet)
        {
            float pipeDiameter = vesselDiameter * 0.22f;
            MakeCylinder("Inlet_Pipe", generated.transform,
                new Vector3(0f, vesselHeight * 0.5f + 0.65f, 0f),
                pipeDiameter, 1.3f, endCapColour);
            MakeCylinder("Outlet_Pipe", generated.transform,
                new Vector3(0f, -vesselHeight * 0.5f - 0.65f, 0f),
                pipeDiameter, 1.3f, endCapColour);
        }

        Debug.Log("DyeFlow: three-layer reactor visual created. Layer order: Wattle → Coconut → Rapeseed.", this);
    }

    private void MakeCylinder(string objectName, Transform parent, Vector3 localPosition,
        float diameter, float height, Color colour)
    {
        GameObject part = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
        part.name = objectName;
        part.transform.SetParent(parent, false);
        part.transform.localPosition = localPosition;
        // Unity's built-in cylinder is 2 units high and 1 unit in diameter.
        part.transform.localScale = new Vector3(diameter, height * 0.5f, diameter);
        Renderer renderer = part.GetComponent<Renderer>();
        renderer.material = MakeMaterial(colour, false);
    }

    private Material MakeMaterial(Color colour, bool transparent)
    {
        Shader shader = Shader.Find("Standard");
        if (shader == null) shader = Shader.Find("Universal Render Pipeline/Lit");
        if (shader == null) shader = Shader.Find("Sprites/Default");

        Material material = new Material(shader);
        material.color = colour;

        if (transparent)
        {
            // Standard shader transparency settings.
            material.SetFloat("_Mode", 3f);
            material.SetInt("_SrcBlend", (int)UnityEngine.Rendering.BlendMode.SrcAlpha);
            material.SetInt("_DstBlend", (int)UnityEngine.Rendering.BlendMode.OneMinusSrcAlpha);
            material.SetInt("_ZWrite", 0);
            material.DisableKeyword("_ALPHATEST_ON");
            material.EnableKeyword("_ALPHABLEND_ON");
            material.DisableKeyword("_ALPHAPREMULTIPLY_ON");
            material.renderQueue =  TransparentQueue();
        }
        return material;
    }

    private int TransparentQueue()
    {
        return (int)UnityEngine.Rendering.RenderQueue.Transparent;
    }

    private void DestroyObjectSafe(Object obj)
    {
        if (Application.isPlaying) Destroy(obj);
        else DestroyImmediate(obj);
    }
}
