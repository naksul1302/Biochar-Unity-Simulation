
using UnityEngine;

public class DyeFlowAnimation : MonoBehaviour
{
    public int dropletCount = 8;
    public float flowSpeed = 1.2f;
    public float topY = 0.9f;
    public float bottomY = -0.9f;
    public float dropletSize = 0.12f;

    private Transform[] droplets;
    private float[] offsets;
    private Material dyeMaterial;

    void Start()
    {
        droplets = new Transform[dropletCount];
        offsets = new float[dropletCount];

        Shader shader = Shader.Find("Universal Render Pipeline/Lit");
        if (shader == null)
            shader = Shader.Find("Standard");

        dyeMaterial = new Material(shader);
        dyeMaterial.color = new Color(0.1f, 0.45f, 1f, 1f);

        for (int i = 0; i < dropletCount; i++)
        {
            GameObject drop = GameObject.CreatePrimitive(
                PrimitiveType.Sphere
            );

            drop.name = "Animated_Wastewater_Droplet_" + i;
            Destroy(drop.GetComponent<Collider>());

            Renderer rend = drop.GetComponent<Renderer>();
            rend.material = dyeMaterial;

            drop.transform.localScale =
                Vector3.one * dropletSize;

            droplets[i] = drop.transform;
            offsets[i] = (float)i / dropletCount;

            UpdateDropletPosition(i);
        }
    }

    void Update()
    {
        for (int i = 0; i < dropletCount; i++)
        {
            offsets[i] += flowSpeed * Time.deltaTime /
                          (topY - bottomY);

            offsets[i] = Mathf.Repeat(offsets[i], 1f);

            UpdateDropletPosition(i);
        }
    }

    void UpdateDropletPosition(int i)
    {
        float y = Mathf.Lerp(topY, bottomY, offsets[i]);

        droplets[i].position =
            transform.TransformPoint(new Vector3(0f, y, 0f));
    }

    void OnDestroy()
    {
        if (droplets != null)
        {
            foreach (Transform drop in droplets)
            {
                if (drop != null)
                    Destroy(drop.gameObject);
            }
        }

        if (dyeMaterial != null)
            Destroy(dyeMaterial);
    }
}
