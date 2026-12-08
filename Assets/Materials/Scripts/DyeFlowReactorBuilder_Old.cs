
using UnityEngine;

public class DyeFlowReactorBuilder_Old : MonoBehaviour
{
    private const string RootName = "DyeFlow_Reactor_Generated";

    [ContextMenu("Build DyeFlow Reactor")]
    public void BuildReactor()
    {
        Transform previous = transform.Find(RootName);

        if (previous != null)
        {
            if (Application.isPlaying)
                Destroy(previous.gameObject);
            else
                DestroyImmediate(previous.gameObject);
        }

        GameObject root = new GameObject(RootName);
        root.transform.SetParent(transform, false);

        Material glass = MakeMaterial(
            new Color(0.55f, 0.85f, 1f, 0.12f), true);

        Material steel = MakeMaterial(
            new Color(0.48f, 0.54f, 0.62f));

        Material wattle = MakeMaterial(
            new Color(0.30f, 0.12f, 0.055f));

        Material coconut = MakeMaterial(
            new Color(0.10f, 0.075f, 0.055f));

        Material rapeseed = MakeMaterial(
            new Color(0.68f, 0.40f, 0.12f));

        Material red = MakeMaterial(new Color(0.9f, 0.04f, 0.12f));
        Material blue = MakeMaterial(new Color(0.05f, 0.25f, 1f));
        Material green = MakeMaterial(new Color(0.05f, 0.75f, 0.25f));

        // Transparent outer reactor shell
        Cylinder(root.transform, "Transparent Glass Reactor",
            new Vector3(0, 0, 0),
            new Vector3(2.15f, 2.25f, 2.15f), glass);

        // Three biochar beds
        Cylinder(root.transform, "01 - Wattle Bark Biochar",
            new Vector3(0, 1.35f, 0),
            new Vector3(1.65f, 0.48f, 1.65f), wattle);

        Cylinder(root.transform, "02 - Coconut Shell Biochar",
            new Vector3(0, 0, 0),
            new Vector3(1.65f, 0.48f, 1.65f), coconut);

        Cylinder(root.transform, "03 - Rapeseed Residue Biochar",
            new Vector3(0, -1.35f, 0),
            new Vector3(1.65f, 0.48f, 1.65f), rapeseed);

        // Reactor end caps
        Cylinder(root.transform, "Upper Steel Cap",
            new Vector3(0, 2.3f, 0),
            new Vector3(2.25f, 0.16f, 2.25f), steel);

        Cylinder(root.transform, "Lower Steel Cap",
            new Vector3(0, -2.3f, 0),
            new Vector3(2.25f, 0.16f, 2.25f), steel);

        // Inlet and outlet
        Cylinder(root.transform, "Wastewater Inlet",
            new Vector3(0, 2.85f, 0),
            new Vector3(0.28f, 0.65f, 0.28f), steel);

        Cylinder(root.transform, "Treated Water Outlet",
            new Vector3(0, -2.85f, 0),
            new Vector3(0.28f, 0.65f, 0.28f), steel);

        // Dye identification markers
        Sphere(root.transform, "Congo Red - CR",
            new Vector3(-0.48f, 2.58f, 0), 0.20f, red);

        Sphere(root.transform, "Methylene Blue - MB",
            new Vector3(0, 2.58f, 0), 0.20f, blue);

        Sphere(root.transform, "Reactive Black 5 - RB5",
            new Vector3(0.48f, 2.58f, 0), 0.20f, green);

        // Labels on the side of the reactor
        Label(root.transform, "LAYER 1\nWATTLE BARK",
            new Vector3(1.35f, 1.35f, 0), 0.15f);

        Label(root.transform, "LAYER 2\nCOCONUT BIOCHAR",
            new Vector3(1.35f, 0, 0), 0.15f);

        Label(root.transform, "LAYER 3\nRAPESEED BIOCHAR",
            new Vector3(1.35f, -1.35f, 0), 0.15f);

        Label(root.transform, "MIXED DYE WASTEWATER INLET",
            new Vector3(0, 3.55f, 0), 0.13f);

        Label(root.transform, "TREATED WATER OUTLET",
            new Vector3(0, -3.55f, 0), 0.13f);

        Label(root.transform, "CR: RED   MB: BLUE   RB5: GREEN",
            new Vector3(0, -4.0f, 0), 0.12f);

        Debug.Log("DyeFlow reactor rebuilt successfully.");
    }

    private Material MakeMaterial(Color color, bool transparent = false)
    {
        Shader shader = Shader.Find("Universal Render Pipeline/Lit");

        if (shader == null)
            shader = Shader.Find("Standard");

        Material material = new Material(shader);
        material.color = color;

        if (transparent)
        {
            material.SetFloat("_Surface", 1);
            material.SetFloat("_Mode", 3);
            material.SetInt("_SrcBlend",
                (int)UnityEngine.Rendering.BlendMode.SrcAlpha);
            material.SetInt("_DstBlend",
                (int)UnityEngine.Rendering.BlendMode.OneMinusSrcAlpha);
            material.SetInt("_ZWrite", 0);
            material.renderQueue = 3000;
            material.EnableKeyword("_SURFACE_TYPE_TRANSPARENT");
            material.EnableKeyword("_ALPHABLEND_ON");
        }

        return material;
    }

    private void Cylinder(Transform parent, string objectName,
        Vector3 position, Vector3 scale, Material material)
    {
        GameObject obj = GameObject.CreatePrimitive(
            PrimitiveType.Cylinder);

        obj.name = objectName;
        obj.transform.SetParent(parent, false);
        obj.transform.localPosition = position;
        obj.transform.localScale = scale;
        obj.GetComponent<Renderer>().sharedMaterial = material;
    }

    private void Sphere(Transform parent, string objectName,
        Vector3 position, float size, Material material)
    {
        GameObject obj = GameObject.CreatePrimitive(
            PrimitiveType.Sphere);

        obj.name = objectName;
        obj.transform.SetParent(parent, false);
        obj.transform.localPosition = position;
        obj.transform.localScale = Vector3.one * size;
        obj.GetComponent<Renderer>().sharedMaterial = material;
    }

    private void Label(Transform parent, string message,
        Vector3 position, float size)
    {
        GameObject obj = new GameObject(message);
        obj.transform.SetParent(parent, false);
        obj.transform.localPosition = position;

        TextMesh text = obj.AddComponent<TextMesh>();
        text.text = message;
        text.fontSize = 48;
        text.characterSize = size;
        text.anchor = TextAnchor.MiddleCenter;
        text.alignment = TextAlignment.Center;
        text.color = Color.white;
    }
}
