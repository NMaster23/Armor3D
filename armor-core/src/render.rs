use crate::gumball::Gumball;
use crate::camera::{Camera, CameraUniform};
use crate::reference_image::ReferenceImageLayer;
use std::collections::HashMap;
use std::path::Path;
use crate::viewport::{PolyLine, TextEntity, Viewport};
use crate::{GRAPH_INDICES, GRAPH_VERTICES, Vertex};
use cgmath::Vector3;
use egui_wgpu::ScreenDescriptor;
use glyphon::fontdb::Query;
use glyphon::{
    Attrs, Buffer, Color, Family, FontSystem, Metrics, Resolution, SwashCache, TextArea, TextAtlas, TextBounds, TextRenderer,
};
use wgpu::{DepthStencilState, TextureFormat};
use std::sync::Arc;
use wgpu::util::DeviceExt;
use winit::dpi::PhysicalPosition;
use winit::window::Window;
const INITIAL_POINT_SIZE: usize = 16;
const MATERIAL_TEXTURE_SIZE: u32 = 512;
const BUILTIN_MATERIAL_COUNT: usize = 9;
const MATERIAL_LAYER_COUNT: u32 = 33;
const MATERIAL_COLOR_MAPS: [&[u8]; BUILTIN_MATERIAL_COUNT] = [
    include_bytes!("../../Assets/Materials/Concrete049/Concrete049_2K-PNG_Color.png"),
    include_bytes!("../../Assets/Materials/DiamondPlate005B/DiamondPlate005B_2K-PNG_Color.png"),
    include_bytes!("../../Assets/Materials/Fabric004/Fabric004_2K-PNG_Color.png"),
    include_bytes!("../../Assets/Materials/Metal050A/DiamondPlate009_2K-PNG_Color.png"),
    include_bytes!("../../Assets/Materials/Metal063/Metal063_2K-JPG_Color.jpg"),
    include_bytes!("../../Assets/Materials/Plastic007/Plastic007_2K-PNG_Color.png"),
    include_bytes!("../../Assets/Materials/Rubber001/Rubber001_2K-PNG_Color.png"),
    include_bytes!("../../Assets/Materials/Wood051/Wood051_2K-PNG_Color.png"),
    include_bytes!("../../Assets/Materials/Fabric086/Fabric086_4K-JPG_Color.jpg")
];
fn create_material_texture_resources(
    device: &wgpu::Device,
    queue: &wgpu::Queue,) -> (wgpu::Texture, wgpu::TextureView, wgpu::Sampler, wgpu::BindGroupLayout, wgpu::BindGroup) {
    let texture = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("Embedded CAD Material Color Maps"),
        size: wgpu::Extent3d {
            width: MATERIAL_TEXTURE_SIZE,
            height: MATERIAL_TEXTURE_SIZE,
            depth_or_array_layers: MATERIAL_LAYER_COUNT, },
        mip_level_count: 1,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format: wgpu::TextureFormat::Rgba8UnormSrgb,
        usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
        view_formats: &[], });
    for (layer, encoded) in MATERIAL_COLOR_MAPS.iter().enumerate() {
        let image = image::load_from_memory(encoded)
            .expect("embedded material color map is valid")
            .resize_exact(
                MATERIAL_TEXTURE_SIZE,
                MATERIAL_TEXTURE_SIZE,
                image::imageops::FilterType::Lanczos3, )
            .to_rgba8();
        queue.write_texture(
            wgpu::TexelCopyTextureInfoBase {
                texture: &texture,
                mip_level: 0,
                origin: wgpu::Origin3d { x: 0, y: 0, z: layer as u32 },
                aspect: wgpu::TextureAspect::All,},
            image.as_raw(),
            wgpu::TexelCopyBufferLayout {
                offset: 0,
                bytes_per_row: Some(MATERIAL_TEXTURE_SIZE * 4),
                rows_per_image: Some(MATERIAL_TEXTURE_SIZE),},
            wgpu::Extent3d {
                width: MATERIAL_TEXTURE_SIZE,
                height: MATERIAL_TEXTURE_SIZE,
                depth_or_array_layers: 1,},
        );
    }
    let view = texture.create_view(&wgpu::TextureViewDescriptor {
        label: Some("Material Color Map Array View"),
        dimension: Some(wgpu::TextureViewDimension::D2Array),
        base_array_layer: 0,
        array_layer_count: Some(MATERIAL_LAYER_COUNT),
        ..Default::default()});
    let white = vec![255u8; (MATERIAL_TEXTURE_SIZE * MATERIAL_TEXTURE_SIZE * 4) as usize];
    for layer in BUILTIN_MATERIAL_COUNT..MATERIAL_LAYER_COUNT as usize {
        queue.write_texture(
            wgpu::TexelCopyTextureInfoBase {
                texture: &texture, mip_level: 0, origin: wgpu::Origin3d {x:0, y:0, z: layer as u32}, aspect: wgpu::TextureAspect::All,
            },
            &white, wgpu::TexelCopyBufferLayout {
                offset: 0, bytes_per_row: Some(MATERIAL_TEXTURE_SIZE * 4), rows_per_image: Some(MATERIAL_TEXTURE_SIZE)
            },
            wgpu::Extent3d {
                width: MATERIAL_TEXTURE_SIZE,
                height: MATERIAL_TEXTURE_SIZE,
                depth_or_array_layers: 1,
            }
        );
    }
    let sampler = device.create_sampler(&wgpu::SamplerDescriptor {
        label: Some("Repeating Material Sampler"),
        address_mode_u: wgpu::AddressMode::Repeat,
        address_mode_v: wgpu::AddressMode::Repeat,
        mag_filter: wgpu::FilterMode::Linear,
        min_filter: wgpu::FilterMode::Linear,
        mipmap_filter: wgpu::MipmapFilterMode::Linear,
        ..Default::default() });
    let layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
        label: Some("Material Texture Array Layout"),
        entries: &[
            wgpu::BindGroupLayoutEntry {
                binding: 0,
                visibility: wgpu::ShaderStages::FRAGMENT,
                ty: wgpu::BindingType::Texture {
                    sample_type: wgpu::TextureSampleType::Float { filterable: true },
                    view_dimension: wgpu::TextureViewDimension::D2Array,
                    multisampled: false, },
                count: None,
            },
            wgpu::BindGroupLayoutEntry {
                binding: 1,
                visibility: wgpu::ShaderStages::FRAGMENT,
                ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Filtering),
                count: None,
            },
        ],
    });
    let bind_group = device.create_bind_group(&wgpu::BindGroupDescriptor {
        label: Some("Material Texture Array Bind Group"),
        layout: &layout,
        entries: &[
            wgpu::BindGroupEntry { binding: 0, resource: wgpu::BindingResource::TextureView(&view) },
            wgpu::BindGroupEntry { binding: 1, resource: wgpu::BindingResource::Sampler(&sampler) },
        ],
    });
    (texture, view, sampler, layout, bind_group)
}

const FALLBACK_FONT: &'static [u8] = include_bytes!("..\\..\\Assets\\FiraSans-Regular.ttf");

const MESH_SHADER: &str = r#"
struct CameraLightUniform {
    view_proj: mat4x4<f32>,
    light_pos: vec4<f32>,
};

@group(0) @binding(0)
var<uniform> camera_light: CameraLightUniform;

@group(1) @binding(0)
var material_texture: texture_2d<f32>;

@group(1) @binding(1)
var material_sampler: sampler;

struct VertexInput {
    @location(0) position: vec3<f32>,
    @location(1) normal: vec3<f32>,
    @location(2) texture_coordinates: vec2<f32>,
    @location(3) color: vec4<f32>,
};

struct VertexOutput {
    @builtin(position) clip_position: vec4<f32>,
    @location(0) texture_coordinates: vec2<f32>,
    @location(1) color: vec4<f32>,
    @location(2) world_position: vec3<f32>,
    @location(3) normal: vec3<f32>
    };

@vertex
fn vs_main(input: VertexInput) -> VertexOutput {
    var output: VertextOutput;
    output.clip_position =
        camera_light.view_proj * vec4<f32>(input.position, 1.0);
    output.texture_coordinates = input.texture_coordinates;
    output.color = input.color;
    output.world_position = input.position;
    output.normal = input.normal;
    return output;
}

@fragment
fn fs_main(input: VertexOutput) -> @location(0) vec4<f32> {
    let texel = textureSample(
    material_texture, material_sampler,input.texture_coordinates);
    let base_color = texel * input.color;
    let normal = normalize(input.normal);
    let light_direction = normalize(
    camera_light.light_pos.xyz - input.world_position);
    let diffuse = max(dot(normal, light_direction),0.0);
    let ambient = 0.32;
    let lighting = ambient + diffuse * 0.68;
    return vec4<f32>(base_color.rgb * lighting, base_color.a);
}
"#;

pub struct State {
    surface: wgpu::Surface<'static>,
    device: wgpu::Device,
    custom_material_indices: HashMap<String, u32>,
    next_custom_material_layer: u32,
    queue: wgpu::Queue,
    config: wgpu::SurfaceConfiguration,
    pub white_viewport: bool,
    font_system: FontSystem,
    swash_cache: SwashCache,
    text_viewport: glyphon::Viewport,
    text_atlas: TextAtlas,
    text_renderer: TextRenderer,
    text_buffer: Buffer,
    is_surface_configured: bool,
    pub(crate) window: Option<Arc<Window>>,
    render_pipeline: wgpu::RenderPipeline,
    graph_pipeline: wgpu::RenderPipeline,
    reference_image: ReferenceImageLayer,
    graph_index_buffer: wgpu::Buffer,
    graph_vertex_buffer: wgpu::Buffer,
    point_buffer: wgpu::Buffer,
    point_buffer_capacity: usize,
    num_indices: u32,
    point_vertices: Vec<Vertex>,
    pub osnap: bool,
    pub active_polyline: Vec<Vector3<f32>>,
    camera_uniform: CameraUniform,
    camera_buffer: wgpu::Buffer,
    camera_bind_group: wgpu::BindGroup,
    _material_texture: wgpu::Texture,
    _material_texture_view: wgpu::TextureView,
    _material_sampler: wgpu::Sampler,
    _material_bind_group_layout: wgpu::BindGroupLayout,
    material_bind_group: wgpu::BindGroup,
    cursor_pos: PhysicalPosition<f64>,
    holding_left: bool,
    pub entities: Vec<PolyLine>,
    pub selected_entity: Option<usize>,
    next_entity: usize,
    pub viewport: Viewport,
    text_pos: Vector3<f32>,
    pub(crate) egui_winit: Option<egui_winit::State>,
    egui_ctx: egui::Context,
    egui_renderer: egui_wgpu::Renderer,
    depth_texture: wgpu::Texture,
    depth_view: wgpu::TextureView,
}

impl State {
    pub fn register_custom_material(&mut self, name:&str, image_path: &str) -> anyhow::Result<u32> {
    if let Some(layer) = self.custom_material_indices.get(name) {
        return Ok(*layer);
    }
    if self.next_custom_material_layer >= MATERIAL_LAYER_COUNT {
        anyhow::bail!("Custom material limit reached (24)");
    }
    let image = image::open(Path::new(image_path))?
        .resize_exact(
            MATERIAL_TEXTURE_SIZE,
            MATERIAL_TEXTURE_SIZE,
            image::imageops::FilterType::Lanczos3
        )
        .to_rgba8();
    let layer = self.next_custom_material_layer;
    self.queue.write_texture(
        wgpu::TexelCopyTextureInfoBase {
            texture: &self._material_texture,
            mip_level: 0, origin: wgpu::Origin3d{x: 0, y:0, z: layer},
            aspect: wgpu::TextureAspect::All,
        },
        image.as_raw(),
        wgpu::TexelCopyBufferLayout {
            offset: 0,
            bytes_per_row: Some(MATERIAL_TEXTURE_SIZE * 4),
            rows_per_image: Some(MATERIAL_TEXTURE_SIZE)
        },
        wgpu::Extent3d {
            width: MATERIAL_TEXTURE_SIZE,
            height: MATERIAL_TEXTURE_SIZE,
            depth_or_array_layers: 1,
        },
        );
    self.custom_material_indices.insert(name.to_owned(), layer);
    self.next_custom_material_layer += 1;
    Ok(layer)
}
    pub fn import_reference_image(&mut self, path: &str, opacity: f32) -> anyhow::Result<()> {
        self.reference_image
            .load(&self.device, &self.queue, path, opacity)
    }
    pub fn set_reference_image_rect(&mut self, first: (f32, f32), second: (f32, f32)) -> bool {
        self.reference_image.set_corners(&self.queue, first, second)
    }
    pub fn clear_reference_image(&mut self) {
        self.reference_image.clear();
    }
    pub fn select_reference_at(&mut self, x: f32, y: f32, additive: bool) -> bool {
        let Some(point) = self
            .viewport
            .fetch_point(winit::dpi::PhysicalPosition::new(x as f64, y as f64))
        else {
            return false;
        };
        self.reference_image
            .select_at(&self.queue, (point.x, point.z), additive)
    }
    pub fn select_reference_box(
        &mut self,
        x1: f32,
        y1: f32,
        x2: f32,
        y2: f32,
        additive: bool,
    ) -> bool {
        let Some(first) = self
            .viewport
            .fetch_point(winit::dpi::PhysicalPosition::new(x1 as f64, y1 as f64)) 
        else {
            return false;
        };
        let Some(second) = self
            .viewport
            .fetch_point(winit::dpi::PhysicalPosition::new(x2 as f64, y2 as f64))
        else {
            return false;
        };
        self.reference_image.select_box(
            &self.queue,
            (first.x, first.z),
            (second.x, second.z),
            additive,
        )
    }
    pub fn clear_reference_selection(&mut self) {
        self.reference_image.clear_selection(&self.queue);
    }
    pub fn delete_selected_objects(&mut self) -> usize {
        let mut deleted = self.viewport.delete_selected();
        if self.reference_image.delete_selected(deleted > 0) {
            deleted += 1;
        }
        deleted
    }
    pub fn undo_scene(&mut self) -> bool {
        if let Some(deleted_with_shapes) = self.reference_image.undo_delete() {
            if deleted_with_shapes {
                self.viewport.undo_scene();
            }
            return true;
        }
        self.viewport.undo_scene()
    }
    pub fn redo_scene(&mut self) -> bool {
        if let Some(deleted_with_shapes) = self.reference_image.redo_delete() {
            if deleted_with_shapes {
                self.viewport.redo_scene();
            }
            return true;
        }
        self.viewport.redo_scene()
    }
    pub async fn new(window: Arc<Window>) -> anyhow::Result<State> {
        let size = window.inner_size();
        anyhow::ensure!(size.width > 0 && size.height > 0);
        let instance = wgpu::Instance::new(wgpu::InstanceDescriptor {
            #[cfg(not(target_arch = "wasm32"))]
            backends: wgpu::Backends::PRIMARY,
            #[cfg(target_arch = "wasm32")]
            backends: wgpu::Backends::GL,
            flags: Default::default(),
            memory_budget_thresholds: Default::default(),
            backend_options: Default::default(),
            display: None,
        });
        let surface = instance
            .create_surface(window.clone())
            .expect("Can't create surface");
        let adapter = instance
            .request_adapter(&wgpu::RequestAdapterOptions {
                power_preference: wgpu::PowerPreference::default(),
                compatible_surface: Some(&surface),
                force_fallback_adapter: false,
                apply_limit_buckets: true,
            })
            .await?;
        let (device, queue) = adapter
            .request_device(&wgpu::DeviceDescriptor {
                label: None,
                required_features: wgpu::Features::empty(),
                experimental_features: wgpu::ExperimentalFeatures::disabled(),
                required_limits: if cfg!(target_arch = "wasm32") {
                    wgpu::Limits::downlevel_webgl2_defaults()
                } else {
                    wgpu::Limits::default()
                },
                memory_hints: Default::default(),
                trace: wgpu::Trace::Off,
            })
            .await?;
        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("Shader"),
            source: wgpu::ShaderSource::Wgsl(include_str!("shader.wgsl").into()),
        });
        let graph_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("Shader"),
            source: wgpu::ShaderSource::Wgsl(include_str!("graph_shader.wgsl").into()),
        });
        let surface_caps = surface.get_capabilities(&adapter);
        let surface_format = surface_caps
            .formats
            .iter()
            .find(|f| f.is_srgb())
            .copied()
            .unwrap_or(surface_caps.formats[0]);
        let config = wgpu::SurfaceConfiguration {
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
            format: surface_format,
            width: size.width,
            height: size.height,
            present_mode: surface_caps.present_modes[0],
            alpha_mode: surface_caps.alpha_modes[0],
            view_formats: vec![],
            desired_maximum_frame_latency: 2,
            color_space: wgpu::SurfaceColorSpace::Auto,
        };
        let graph_vertex_buffer = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("Graph Vertex Buffer"),
            contents: bytemuck::cast_slice(GRAPH_VERTICES),
            usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST,
        });
        let graph_index_buffer = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("Graph Index Buffer"),
            contents: bytemuck::cast_slice(GRAPH_INDICES),
            usage: wgpu::BufferUsages::INDEX,
        });
        let point_buffer = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("Point Buffer"),
            size: (INITIAL_POINT_SIZE * std::mem::size_of::<Vertex>()) as u64,
            usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });
        let num_indices = GRAPH_INDICES.len() as u32;
        let camera = Camera {
            eye: (0.0, 1.0, 2.0).into(),
            target: (0.0, 0.0, 0.0).into(),
            up: cgmath::Vector3::unit_y(),
            aspect: config.width as f32 / config.height as f32,
            fov_y: 45.0,
            z_near: 0.1,
            z_far: 100.0,
            orthographic: false,
        };
        let mut camera_uniform = CameraUniform::new();
        camera_uniform.update_view_proj(&camera);
        let camera_buffer = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("Camera Buffer"),
            contents: bytemuck::cast_slice(&[camera_uniform]),
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
        });
        let camera_bind_group_layout =
            device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
                entries: &[wgpu::BindGroupLayoutEntry {
                    binding: 0,
                    visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
                    ty: wgpu::BindingType::Buffer {
                        ty: wgpu::BufferBindingType::Uniform,
                        has_dynamic_offset: false,
                        min_binding_size: None,
                    },
                    count: None,
                }],
                label: Some("camera_bind_group_layout"),
            });
        let reference_image =
            ReferenceImageLayer::new(&device, config.format, &camera_bind_group_layout);
        let camera_bind_group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            layout: &camera_bind_group_layout,
            entries: &[wgpu::BindGroupEntry {
                binding: 0,
                resource: camera_buffer.as_entire_binding(),
            }],
            label: Some("camera_bind_group"),
        });
        let (
            material_texture,
            material_texture_view,
            material_sampler,
            material_bind_group_layout,
            material_bind_group,
        ) = create_material_texture_resources(&device, &queue);
        let render_pipeline_layout =
            device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
                label: Some("Render Pipeline Layout"),
                bind_group_layouts: &[
                    Some(&camera_bind_group_layout),
                    Some(&material_bind_group_layout),
                ],
                immediate_size: 0,
            });
        let render_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("Render Pipeline"),
            layout: Some(&render_pipeline_layout),
            vertex: wgpu::VertexState {
                module: &shader,
                entry_point: Some("vs_main"),
                compilation_options: wgpu::PipelineCompilationOptions::default(),
                buffers: &[Some(Vertex::desc())],
            },
            fragment: Some(wgpu::FragmentState {
                module: &shader,
                entry_point: Some("fs_main"),
                targets: &[Some(wgpu::ColorTargetState {
                    format: config.format,
                    blend: Some(wgpu::BlendState::REPLACE),
                    write_mask: wgpu::ColorWrites::ALL,
                })],
                compilation_options: wgpu::PipelineCompilationOptions::default(),
            }),
            primitive: wgpu::PrimitiveState {
                topology: wgpu::PrimitiveTopology::TriangleList,
                strip_index_format: None,
                front_face: wgpu::FrontFace::Ccw,
                cull_mode: None,
                polygon_mode: wgpu::PolygonMode::Fill,
                unclipped_depth: false,
                conservative: false,
            },
            depth_stencil: Self::depth_stencil_state(true),
            multisample: wgpu::MultisampleState {
                count: 1,
                mask: !0,
                alpha_to_coverage_enabled: false,
            },
            multiview_mask: None,
            cache: None,
        });
        let graph_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("Render Pipeline"),
            layout: Some(&render_pipeline_layout),
            vertex: wgpu::VertexState {
                module: &graph_shader,
                entry_point: Some("vs_main"),
                compilation_options: wgpu::PipelineCompilationOptions::default(),
                buffers: &[Some(Vertex::desc())],
            },
            fragment: Some(wgpu::FragmentState {
                module: &graph_shader,
                entry_point: Some("fs_main"),
                targets: &[Some(wgpu::ColorTargetState {
                    format: config.format,
                    blend: Some(wgpu::BlendState::ALPHA_BLENDING),
                    write_mask: wgpu::ColorWrites::ALL,
                })],
                compilation_options: wgpu::PipelineCompilationOptions::default(),
            }),
            primitive: wgpu::PrimitiveState {
                topology: wgpu::PrimitiveTopology::TriangleList,
                strip_index_format: None,
                front_face: wgpu::FrontFace::Ccw,
                cull_mode: None,
                polygon_mode: wgpu::PolygonMode::Fill,
                unclipped_depth: false,
                conservative: false,
            },
            depth_stencil: Self::depth_stencil_state(false),
            multisample: wgpu::MultisampleState {
                count: 1,
                mask: !0,
                alpha_to_coverage_enabled: false,
            },
            multiview_mask: None,
            cache: None,
        });
        let viewport = Viewport::new(size.width, size.height);
        let mut font_system = FontSystem::new();
        let cache = glyphon::Cache::new(&device);
        let text_viewport = glyphon::Viewport::new(&device, &cache);
        let swash_cache = SwashCache::new();
        let cache_state = wgpu::MultisampleState::default();
        let mut text_atlas = TextAtlas::new(&device, &queue, &cache, config.format);
        let text_renderer = TextRenderer::new(&mut text_atlas, &device, cache_state, Self::depth_stencil_state(false));
        let mut text_buffer = Buffer::new(&mut font_system, Metrics::new(16.0, 20.0));
        text_buffer.set_size(Some(size.width as f32), Some(size.height as f32));
        text_buffer.set_text(
            "",
            &Attrs::new().family(glyphon::Family::SansSerif),
            glyphon::Shaping::Advanced,
            None,
        );
        let egui_ctx = egui::Context::default();
        let output_color_format = config.format;
        let options = egui_wgpu::RendererOptions::default();
        let egui_winit = egui_winit::State::new(
            egui_ctx.clone(),
            egui::ViewportId::ROOT,
            window.as_ref(),
            Some(window.scale_factor() as f32),
            window.theme(),
            Some(device.limits().max_texture_dimension_2d as usize),
        );
        let egui_renderer = egui_wgpu::Renderer::new(&device, output_color_format, options);
        let (depth_texture, depth_view) = Self::create_depth_texture(&device, size.width, size.height);
        Ok(Self {
            reference_image,
            custom_material_indices: HashMap::new(),
            next_custom_material_layer: BUILTIN_MATERIAL_COUNT as u32,
            surface,
            device,
            queue,
            config,
            font_system,
            swash_cache,
            text_viewport,
            text_atlas,
            text_renderer,
            text_buffer,
            is_surface_configured: true,
            white_viewport: false,
            render_pipeline,
            graph_pipeline,
            window: Some(window),
            graph_vertex_buffer,
            graph_index_buffer,
            num_indices,
            point_vertices: Vec::new(),
            osnap: true,
            active_polyline: Vec::new(),
            point_buffer,
            point_buffer_capacity: INITIAL_POINT_SIZE,
            camera_uniform,
            camera_buffer,
            camera_bind_group,
            _material_texture: material_texture,
            _material_texture_view: material_texture_view,
            _material_sampler: material_sampler,
            _material_bind_group_layout: material_bind_group_layout,
            material_bind_group,
            cursor_pos: PhysicalPosition::new(0.0, 0.0),
            holding_left: false,
            entities: Vec::new(),
            selected_entity: None,
            next_entity: 0,
            viewport,
            text_pos: Vector3::new(0.0, 0.0, 0.0),
            egui_winit: Some(egui_winit),
            egui_ctx: egui_ctx,
            egui_renderer,
            depth_texture,
            depth_view,
        })
    }
    pub fn get_all_fonts(
        &mut self,
    ) -> Vec<String> {
        let mut names: Vec<String> = self
            .font_system
            .db()
            .faces()
            .flat_map(|f| f.families.iter().map(|(name, lang)| name.clone()))
            .collect();
        names.sort();
        names.dedup();
        names
    }
    pub fn add_text(
        &mut self,
        mut entity: TextEntity,
        font_name: &str,
        font_family: Family<'_>,
    ) -> bool {
        if !self.viewport.draw_text(entity.text.clone(), entity.pos, entity.quat, entity.color, entity.size, entity.depth) {
            return false;
        }
        let query = Query {
            families: &[Family::Name(font_name), font_family],
            ..Default::default()
        };
        if let Some(id) = self.font_system.db().query(&query) {
            self.font_system.db().with_face_data(id, |f_b, f_i| {
                if let Ok(verts) = Viewport::render_text(&entity, f_b) {
                    let mut text_entities = self.viewport.text_entities.last_mut();
                    text_entities.expect("Error unwrapping text entities").cached_vertices.extend(verts);
                }
            });
        } else {
            if let Ok(verts) = Viewport::render_text(&entity, FALLBACK_FONT) {
                let mut text_entities = self.viewport.text_entities.last_mut();
                text_entities.expect("Error unwrapping text entities").cached_vertices.extend(verts);
            }
        }
        self.viewport.redraw = true;
        self.viewport.rebuild_vertices();
        true
    }
    pub async fn new_embedded(hwnd: isize, width: u32, height: u32) -> anyhow::Result<State> {
        use raw_window_handle::{
            RawDisplayHandle, RawWindowHandle, Win32WindowHandle, WindowsDisplayHandle,
        };
        use std::num::NonZeroIsize;

        let instance = wgpu::Instance::new(wgpu::InstanceDescriptor {
            backends: wgpu::Backends::PRIMARY,
            flags: Default::default(),
            memory_budget_thresholds: Default::default(),
            backend_options: Default::default(),
            display: None,
        });
        let window_handle = Win32WindowHandle::new(
            NonZeroIsize::new(hwnd).ok_or_else(|| anyhow::anyhow!("invalid HWND"))?,
        );
        let surface = unsafe {
            instance.create_surface_unsafe(wgpu::SurfaceTargetUnsafe::RawHandle {
                raw_display_handle: Some(RawDisplayHandle::Windows(WindowsDisplayHandle::new())),
                raw_window_handle: RawWindowHandle::Win32(window_handle),
            })?
        };
        Self::new_with_surface(instance, surface, width, height).await
    }
    pub async fn new_with_surface(
        instance: wgpu::Instance,
        surface: wgpu::Surface<'static>,
        width: u32,
        height: u32,
    ) -> anyhow::Result<State> {
        let adapter = instance
            .request_adapter(&wgpu::RequestAdapterOptions {
                power_preference: wgpu::PowerPreference::default(),
                compatible_surface: Some(&surface),
                force_fallback_adapter: false,
                apply_limit_buckets: true,
            })
            .await?;
        let (device, queue) = adapter
            .request_device(&wgpu::DeviceDescriptor {
                label: None,
                required_features: wgpu::Features::empty(),
                experimental_features: wgpu::ExperimentalFeatures::disabled(),
                required_limits: wgpu::Limits::default(),
                memory_hints: Default::default(),
                trace: wgpu::Trace::Off,
            })
            .await?;
        let surface_caps = surface.get_capabilities(&adapter);
        let surface_format = surface_caps
            .formats
            .iter()
            .find(|format| format.is_srgb())
            .copied()
            .unwrap_or(surface_caps.formats[0]);
        let config = wgpu::SurfaceConfiguration {
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
            format: surface_format,
            width,
            height,
            present_mode: surface_caps.present_modes[0],
            alpha_mode: surface_caps.alpha_modes[0],
            view_formats: vec![],
            desired_maximum_frame_latency: 2,
            color_space: wgpu::SurfaceColorSpace::Auto,
        };
        surface.configure(&device, &config);

        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("Shader"),
            source: wgpu::ShaderSource::Wgsl(include_str!("shader.wgsl").into()),
        });
        let graph_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("Graph Shader"),
            source: wgpu::ShaderSource::Wgsl(include_str!("graph_shader.wgsl").into()),
        });
        let graph_vertex_buffer = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("Graph Vertex Buffer"),
            contents: bytemuck::cast_slice(GRAPH_VERTICES),
            usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST,
        });
        let graph_index_buffer = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("Graph Index Buffer"),
            contents: bytemuck::cast_slice(GRAPH_INDICES),
            usage: wgpu::BufferUsages::INDEX,
        });
        let point_buffer = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("Point Buffer"),
            size: (INITIAL_POINT_SIZE * std::mem::size_of::<Vertex>()) as u64,
            usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });
        let camera = Camera {
            eye: (0.0, 1.0, 2.0).into(),
            target: (0.0, 0.0, 0.0).into(),
            up: cgmath::Vector3::unit_y(),
            aspect: width as f32 / height.max(1) as f32,
            fov_y: 45.0,
            z_near: 0.1,
            z_far: 100.0,
            orthographic: false,
        };
        let mut camera_uniform = CameraUniform::new();
        camera_uniform.update_view_proj(&camera);
        let camera_buffer = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("Camera Buffer"),
            contents: bytemuck::cast_slice(&[camera_uniform]),
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
        });
        let camera_bind_group_layout =
            device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
                entries: &[wgpu::BindGroupLayoutEntry {
                    binding: 0,
                    visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
                    ty: wgpu::BindingType::Buffer {
                        ty: wgpu::BufferBindingType::Uniform,
                        has_dynamic_offset: false,
                        min_binding_size: None,
                    },
                    count: None,
                }],
                label: Some("camera_bind_group_layout"),
            });
        let reference_image =
            ReferenceImageLayer::new(&device, config.format, &camera_bind_group_layout);
        let camera_bind_group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            layout: &camera_bind_group_layout,
            entries: &[wgpu::BindGroupEntry {
                binding: 0,
                resource: camera_buffer.as_entire_binding(),
            }],
            label: Some("camera_bind_group"),
        });
        let (
            material_texture,
            material_texture_view,
            material_sampler,
            material_bind_group_layout,
            material_bind_group,
        ) = create_material_texture_resources(&device, &queue);
        let render_pipeline_layout =
            device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
                label: Some("Render Pipeline Layout"),
                bind_group_layouts: &[
                    Some(&camera_bind_group_layout),
                    Some(&material_bind_group_layout),
                ],
                immediate_size: 0,
            });
        let create_pipeline = |module: &wgpu::ShaderModule, blend, depth_write: bool| {
            device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
                label: Some("Render Pipeline"),
                layout: Some(&render_pipeline_layout),
                vertex: wgpu::VertexState {
                    module,
                    entry_point: Some("vs_main"),
                    compilation_options: wgpu::PipelineCompilationOptions::default(),
                    buffers: &[Some(Vertex::desc())],
                },
                fragment: Some(wgpu::FragmentState {
                    module,
                    entry_point: Some("fs_main"),
                    targets: &[Some(wgpu::ColorTargetState {
                        format: config.format,
                        blend,
                        write_mask: wgpu::ColorWrites::ALL,
                    })],
                    compilation_options: wgpu::PipelineCompilationOptions::default(),
                }),
                primitive: wgpu::PrimitiveState::default(),
                depth_stencil: Self::depth_stencil_state(depth_write),
                multisample: wgpu::MultisampleState::default(),
                multiview_mask: None,
                cache: None,
            })
        };
        let render_pipeline = create_pipeline(&shader, Some(wgpu::BlendState::REPLACE), true);
        let graph_pipeline = create_pipeline(&graph_shader, Some(wgpu::BlendState::ALPHA_BLENDING), false);
        let viewport = Viewport::new(width, height);
        let mut font_system = FontSystem::new();
        let cache = glyphon::Cache::new(&device);
        let _text_viewport = glyphon::Viewport::new(&device, &cache);
        let text_viewport = glyphon::Viewport::new(&device, &cache);
        let swash_cache = SwashCache::new();
        let _cache_state = wgpu::MultisampleState::default();
        let mut text_atlas = TextAtlas::new(&device, &queue, &cache, config.format);
        let text_renderer = TextRenderer::new(
            &mut text_atlas,
            &device,
            wgpu::MultisampleState::default(),
            Self::depth_stencil_state(false),
        );
        let mut text_buffer = Buffer::new(&mut font_system, Metrics::new(16.0, 20.0));
        text_buffer.set_size(Some(width as f32), Some(height as f32));
        text_buffer.shape_until_scroll(&mut font_system, false);
        let egui_renderer = egui_wgpu::Renderer::new(
            &device,
            config.format,
            egui_wgpu::RendererOptions::default(),
        );
        let (depth_texture, depth_view) = Self::create_depth_texture(&device, width, height);
        Ok(Self {
            surface,
            reference_image,
            white_viewport: false,
            custom_material_indices: HashMap::new(),
            next_custom_material_layer: BUILTIN_MATERIAL_COUNT as u32,
            device,
            queue,
            config,
            font_system,
            swash_cache,
            text_viewport,
            text_atlas,
            text_renderer,
            text_buffer,
            is_surface_configured: width > 0 && height > 0,
            window: None,
            render_pipeline,
            graph_pipeline,
            graph_index_buffer,
            graph_vertex_buffer,
            point_buffer,
            point_buffer_capacity: INITIAL_POINT_SIZE,
            num_indices: GRAPH_INDICES.len() as u32,
            point_vertices: Vec::new(),
            osnap: true,
            active_polyline: Vec::new(),
            camera_uniform,
            camera_buffer,
            camera_bind_group,
            _material_texture: material_texture,
            _material_texture_view: material_texture_view,
            _material_sampler: material_sampler,
            _material_bind_group_layout: material_bind_group_layout,
            material_bind_group,
            cursor_pos: PhysicalPosition::new(0.0, 0.0),
            holding_left: false,
            entities: Vec::new(),
            selected_entity: None,
            next_entity: 0,
            viewport,
            text_pos: Vector3::new(0.0, 0.0, 0.0),
            egui_winit: None,
            egui_ctx: egui::Context::default(),
            egui_renderer,
            depth_texture,
            depth_view,
        })
    }
    pub fn resize(&mut self, width: u32, height: u32) {
        if width > 0 && height > 0 {
            self.config.width = width;
            self.config.height = height;
            self.viewport.width = width;
            self.viewport.height = height;
            self.viewport.camera.aspect = width as f32 / height as f32;
            self.viewport.rebuild_vertices();
            self.surface.configure(&self.device, &self.config);
            let (depth_texture, depth_view) = Self::create_depth_texture(&self.device, width, height);
            self.is_surface_configured = true;
            self.text_buffer
                .set_size(Some(width as f32), Some(height as f32));
            self.depth_texture = depth_texture;
            self.depth_view = depth_view;
        }
    }

    pub fn render(
        &mut self,
        show_extrude_popup: &mut bool,
        extrude_input: &mut f32,
    ) -> anyhow::Result<()> {
        self.viewport
            .camera_controller
            .update_camera(&mut self.viewport.camera);
        if self.viewport.right_view {
            let target = self.viewport.camera.target;
            let dy = target.y - self.viewport.right_grid_center.y;
            let dz = target.z - self.viewport.right_grid_center.z;
            if dy * dy + dz * dz > 25.0 {
                self.viewport.rebuild_vertices();
            }
        }
        if self.viewport.redraw {
            let vertices = &self.viewport.point_vertices;
            if vertices.len() > self.point_buffer_capacity {
                self.point_buffer_capacity = vertices.len().max(16);
                self.point_buffer = self.device.create_buffer(&wgpu::BufferDescriptor {
                    label: Some("Point Buffer"),
                    size: (self.point_buffer_capacity * std::mem::size_of::<Vertex>()) as u64,
                    usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST,
                    mapped_at_creation: false,
                });
            }
            if !vertices.is_empty() {
                self.queue
                    .write_buffer(&self.point_buffer, 0, bytemuck::cast_slice(vertices));
            }
            self.viewport.redraw = false;
        }
        let target = self.viewport.camera.target;
        let mut grid_vertices = GRAPH_VERTICES.to_vec();
        for vertex in &mut grid_vertices[0..4] {
            vertex.position[0] += target.x;
            vertex.position[1] += target.y;
        }
        for vertex in &mut grid_vertices[4..8] {
            vertex.position[0] += target.x;
            vertex.position[2] += target.z;
        }
        self.queue.write_buffer(&self.graph_vertex_buffer, 0, bytemuck::cast_slice(&grid_vertices));
        self.camera_uniform.update_view_proj(&self.viewport.camera);
        let eye = self.viewport.camera.eye;
        self.camera_uniform.camera_position_mode = [
            eye.x, eye.y, eye.z, if self.white_viewport {1.0} else {0.0}
        ];
        self.queue.write_buffer(
            &self.camera_buffer,
            0,
            bytemuck::cast_slice(&[self.camera_uniform]),
        );
        if let Some(window) = &self.window {
            window.request_redraw();
        }
        self.text_viewport.update(
            &self.queue,
            Resolution {
                width: self.config.width,
                height: self.config.height,
            },
        );
        let text_areas = match self.viewport.world_to_screen(self.text_pos) {
            Some(screen_pos) => vec![TextArea {
                buffer: &self.text_buffer,
                left: screen_pos.x as f32,
                top: screen_pos.y as f32,
                scale: 1.0,
                bounds: TextBounds::default(),
                default_color: Color::rgb(255, 255, 255),
                custom_glyphs: &[],
            }],
            None => Vec::new(),
        };
        self.text_renderer
            .prepare(
                &self.device,
                &self.queue,
                &mut self.font_system,
                &mut self.text_atlas,
                &self.text_viewport,
                text_areas,
                &mut self.swash_cache,
            )
            .map_err(|e| anyhow::anyhow!("Preparing text failed with error: {e}"))?;
        if !self.is_surface_configured {
            return Ok(());
        }
        let output = match self.surface.get_current_texture() {
            wgpu::CurrentSurfaceTexture::Success(surface_texture) => surface_texture,
            wgpu::CurrentSurfaceTexture::Suboptimal(surface_texture) => surface_texture,
            wgpu::CurrentSurfaceTexture::Timeout
            | wgpu::CurrentSurfaceTexture::Occluded
            | wgpu::CurrentSurfaceTexture::Validation => {
                return Ok(());
            }
            wgpu::CurrentSurfaceTexture::Outdated => {
                self.surface.configure(&self.device, &self.config);
                return Ok(());
            }
            wgpu::CurrentSurfaceTexture::Lost => {
                anyhow::bail!("Lost device");
            }
        };
        let view = output
            .texture
            .create_view(&wgpu::TextureViewDescriptor::default());
        let mut encoder = self
            .device
            .create_command_encoder(&wgpu::CommandEncoderDescriptor {
                label: Some("Render Encoder"),
            });
        {
            let mut render_pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("Render Pass"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: &view,
                    resolve_target: None,
                    depth_slice: None,
                    ops: wgpu::Operations {
                        load: wgpu::LoadOp::Clear(if self.white_viewport {
                            wgpu::Color { r: 0.025, g: 0.03, b: 0.045, a: 1.0 }
                        } else {
                            wgpu::Color {
                                r: 0.025, g: 0.03, b: 0.02, a: 1.0
                            }
                        }
                    ),
                        store: wgpu::StoreOp::Store,
                    },
                })],
                depth_stencil_attachment: Some(wgpu::RenderPassDepthStencilAttachment { view: &self.depth_view, depth_ops: Some(wgpu::Operations { load: wgpu::LoadOp::Clear(1.0), store: wgpu::StoreOp::Store }), stencil_ops: None}),
                occlusion_query_set: None,
                timestamp_writes: None,
                multiview_mask: None,
            });
            render_pass.set_bind_group(0, &self.camera_bind_group, &[]);
            self.reference_image.draw(&mut render_pass);
            render_pass.set_bind_group(1, &self.material_bind_group, &[]);
            if !self.viewport.right_view {
                render_pass.set_pipeline(&self.graph_pipeline);
                render_pass.set_vertex_buffer(0, self.graph_vertex_buffer.slice(..));
                render_pass.set_index_buffer(self.graph_index_buffer.slice(..), wgpu::IndexFormat::Uint16);
                if self.white_viewport {
                    render_pass.draw_indexed(6..12, 0, 0..1);
                } else {
                    render_pass.draw_indexed(0..self.num_indices, 0, 0..1);
                }
            }
            if !self.viewport.point_vertices.is_empty() {
                render_pass.set_pipeline(&self.render_pipeline);
                render_pass.set_vertex_buffer(0, self.point_buffer.slice(..));
                render_pass.draw(0..self.viewport.point_vertices.len() as u32, 0..1);
            }
            self.text_renderer
                .render(&mut self.text_atlas, &self.text_viewport, &mut render_pass)
                .map_err(|error| anyhow::anyhow!("Rendering text failed: {error} "))?;
        }
        if let (Some(window), Some(egui_winit)) = (self.window.as_ref(), self.egui_winit.as_mut()) {
            let raw_input = egui_winit.take_egui_input(window);
            let full_output = self.egui_ctx.run_ui(raw_input, |ui| {
                if *show_extrude_popup {
                    egui::Window::new("Extrude Selected")
                        .resizable(false)
                        .collapsible(false)
                        .show(ui.ctx(), |ui| {
                            let Some(sel_id) = self.viewport.selected_entity else {
                                ui.label("Select a shape to extrude");
                                return;
                            };
                            let height_opt = self
                                .viewport
                                .entities
                                .iter()
                                .find(|e| e.id == sel_id)
                                .map(|e| e.height);
                            let Some(mut height) = height_opt else {
                                ui.label("Selected shape not found.");
                                return;
                            };
                            ui.horizontal(|ui| {
                                ui.label("Height: ");
                                if ui
                                    .add(egui::DragValue::new(&mut height).speed(0.1))
                                    .changed()
                                {
                                    self.viewport.extrude_selected(height);
                                }
                                if ui.button("Close").clicked() {
                                    *show_extrude_popup = false;
                                }
                            });
                        });
                    }
            });
            egui_winit.handle_platform_output(window, full_output.platform_output);
            let paint_jobs = self.egui_ctx.tessellate(full_output.shapes, full_output.pixels_per_point);
            let screen_desc = ScreenDescriptor {
                size_in_pixels: [self.config.width, self.config.height],
                pixels_per_point: full_output.pixels_per_point,
            };
            for (id, image_delta) in &full_output.textures_delta.set {
                for image_deltas in image_delta {
                    self.egui_renderer.update_texture(&self.device, &self.queue, *id, image_deltas);
                }
            }
            self.egui_renderer.update_buffers(&self.device, &self.queue, &mut encoder, &paint_jobs, &screen_desc);
            let egui_pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: &view,
                    resolve_target: None,
                    depth_slice: None,
                    ops: wgpu::Operations { load: wgpu::LoadOp::Load, store: wgpu::StoreOp::Store }
                })],
                depth_stencil_attachment: None,
                occlusion_query_set: None,
                timestamp_writes: None,
                multiview_mask: None,
                ..Default::default()
            });
            {
                let mut egui_pass = egui_pass.forget_lifetime();
                self.egui_renderer.render(&mut egui_pass, &paint_jobs, &screen_desc);
            }
            for id in &full_output.textures_delta.free {
                self.egui_renderer.free_texture(id);
            }
        }
        self.queue.submit(std::iter::once(encoder.finish()));
        self.queue.present(output);
        Ok(())
    }
    fn create_depth_texture(device: &wgpu::Device, width: u32, height: u32) -> (wgpu::Texture, wgpu::TextureView) {
        let target_size = wgpu::Extent3d {
            width: width.max(1),
            height: height.max(1),
            depth_or_array_layers: 1,
        };
        let depth_texture = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("Renderer Depth Target"),
            size: target_size,
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Depth32Float,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
            view_formats: &[],
        });
        let depth_view = depth_texture.create_view(&wgpu::TextureViewDescriptor::default());
        (depth_texture, depth_view)
    }
    fn depth_stencil_state(depth_write: bool) -> Option<wgpu::DepthStencilState> {
        let depth_stencil =  Some(wgpu::DepthStencilState {
            format: wgpu::TextureFormat::Depth32Float,
            depth_write_enabled: Some(depth_write),
            depth_compare: Some(wgpu::CompareFunction::LessEqual),
            stencil: wgpu::StencilState::default(),
            bias: wgpu::DepthBiasState::default(),
        });
        depth_stencil
    }

}

pub struct Renderer {
    pipeline: wgpu::RenderPipeline,
    camera_light: wgpu::BindGroupLayout,
    material: wgpu::BindGroupLayout,
    camera_light_buffer: wgpu::Buffer,
    camera_light_bind: wgpu::BindGroup,
    shapes: Vec<ShapeRenderer>,
    color_texture: wgpu::Texture,
    color_view: wgpu::TextureView,
    depth_texture: wgpu::Texture,
    depth_view: wgpu::TextureView,
    output_size: (u32, u32),
    output_format: wgpu::TextureFormat,
}

pub struct ShapeRenderer {
    vertex_buffer: wgpu::Buffer,
    index_buffer: wgpu::Buffer,
    index_count: u32,
    material: Material,
}

pub struct Material {
    texture: wgpu::Texture,
    texture_view: wgpu::TextureView,
    sampler: wgpu::Sampler,
    bind_group: wgpu::BindGroup,
}

impl Material {
    pub fn from_image(
        device: &wgpu::Device,
        queue: &wgpu::Queue,
        layout: &wgpu::BindGroupLayout,
        image: image::DynamicImage,
    ) -> anyhow::Result<Self> {
        let rgba = image.to_rgba8();
        let (width, height) = rgba.dimensions();
        anyhow::ensure!(
            width > 0 && height > 0,
            "Texture Dimensions Must Be Nonzero"
        );
        let texture = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("Material Texture"),
            size: wgpu::Extent3d {
                width,
                height,
                depth_or_array_layers: 1,
            },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Rgba8UnormSrgb,
            usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
            view_formats: &[],
        });
        queue.write_texture(
            wgpu::TexelCopyTextureInfoBase {
                texture: &texture,
                mip_level: 0,
                origin: wgpu::Origin3d::ZERO,
                aspect: wgpu::TextureAspect::All,
            },
            rgba.as_raw(),
            wgpu::TexelCopyBufferLayout {
                offset: 0,
                bytes_per_row: Some(width * 4),
                rows_per_image: Some(height),
            },
            wgpu::Extent3d {
                width,
                height,
                depth_or_array_layers: 1,
            },
        );
        let texture_view = texture.create_view(&wgpu::TextureViewDescriptor::default());
        let sampler = device.create_sampler(&wgpu::SamplerDescriptor {
            address_mode_u: wgpu::AddressMode::ClampToEdge,
            address_mode_v: wgpu::AddressMode::ClampToEdge,
            mag_filter: wgpu::FilterMode::Linear,
            min_filter: wgpu::FilterMode::Linear,
            ..Default::default()
        });
        let bind_group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("Material Bind Group"),
            layout,
            entries: &[
                wgpu::BindGroupEntry {
                    binding: 0,
                    resource: wgpu::BindingResource::TextureView(&texture_view),
                },
                wgpu::BindGroupEntry {
                    binding: 1,
                    resource: wgpu::BindingResource::Sampler(&sampler),
                },
            ],
        });
        Ok(Self {
            texture,
            texture_view,
            sampler,
            bind_group,
        })
    }
}

#[repr(C)]
#[derive(Clone, Copy, bytemuck::Pod, bytemuck::Zeroable)]
pub struct VertexRenderer {
    position: [f32; 3],
    normal: [f32; 3],
    texture_coordinates: [f32; 2],
    color: [f32; 4],
}

#[repr(C)]
#[derive(Clone, Copy, bytemuck::Pod, bytemuck::Zeroable)]
struct CameraLightUniform {
    view_proj: [[f32; 4]; 4],
    light_pos: [f32; 4],
}

impl VertexRenderer {
    fn desc() -> wgpu::VertexBufferLayout<'static> {
        const ATTRIBUTES: [wgpu::VertexAttribute; 4] = [
            wgpu::VertexAttribute {
                offset: 0,
                shader_location: 0,
                format: wgpu::VertexFormat::Float32x3,
            },
            wgpu::VertexAttribute {
                offset: 12,
                shader_location: 1,
                format: wgpu::VertexFormat::Float32x3,
            },
            wgpu::VertexAttribute {
                offset: 24,
                shader_location: 2,
                format: wgpu::VertexFormat::Float32x2,
            },
            wgpu::VertexAttribute {
                offset: 32,
                shader_location: 3,
                format: wgpu::VertexFormat::Float32x4,
            },
        ];
        wgpu::VertexBufferLayout {
            array_stride: std::mem::size_of::<Self>() as wgpu::BufferAddress,
            step_mode: wgpu::VertexStepMode::Vertex,
            attributes: &ATTRIBUTES,
        }
    }
}

impl Renderer {
    pub fn new(
        device: &wgpu::Device,
        width: u32,
        height: u32,
        output_format: wgpu::TextureFormat,
    ) -> anyhow::Result<Self> {
        anyhow::ensure!(
            width > 0 && height > 0,
            "Renderer Dimensions Must Be NonZero"
        );
        let camera_light = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("Camera and Light Layout"),
            entries: &[wgpu::BindGroupLayoutEntry {
                binding: 0,
                visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
                ty: wgpu::BindingType::Buffer {
                    ty: wgpu::BufferBindingType::Uniform,
                    has_dynamic_offset: false,
                    min_binding_size: None,
                },
                count: None,
            }],
        });
        let material = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("Material Layout"),
            entries: &[
                wgpu::BindGroupLayoutEntry {
                    binding: 0,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Float { filterable: true },
                        view_dimension: wgpu::TextureViewDimension::D2,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 1,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Filtering),
                    count: None,
                },
            ],
        });
        let uniform = CameraLightUniform {
            view_proj: [
                [1.0, 0.0, 0.0, 0.0],
                [0.0, 1.0, 0.0, 0.0],
                [0.0, 0.0, 1.0, 0.0],
                [0.0, 0.0, 0.0, 1.0],
            ],
            light_pos: [0.0, 5.0, 0.0, 1.0],
        };
        let camera_light_buffer = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("Camera and Light Buffer"),
            contents: bytemuck::bytes_of(&uniform),
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
        });
        let camera_light_bind = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("Camera and Light Bind Group"),
            layout: &camera_light,
            entries: &[wgpu::BindGroupEntry {
                binding: 0,
                resource: camera_light_buffer.as_entire_binding(),
            }],
        });
        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("Mesh Shader"),
            source: wgpu::ShaderSource::Wgsl(MESH_SHADER.into()),
        });
        let pipeline_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("Mesh Pipeline Layout"),
            bind_group_layouts: &[Some(&camera_light), Some(&material)],
            immediate_size: 0,
        });
        let pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("Mesh Pipeline"),
            layout: Some(&pipeline_layout),
            vertex: wgpu::VertexState {
                module: &shader,
                entry_point: Some("vs_main"),
                compilation_options: wgpu::PipelineCompilationOptions::default(),
                buffers: &[Some(VertexRenderer::desc())],
            },
            fragment: Some(wgpu::FragmentState {
                module: &shader,
                entry_point: Some("fs_main"),
                compilation_options: wgpu::PipelineCompilationOptions::default(),
                targets: &[Some(wgpu::ColorTargetState {
                    format: output_format,
                    blend: Some(wgpu::BlendState::REPLACE),
                    write_mask: wgpu::ColorWrites::ALL,
                })],
            }),
            primitive: wgpu::PrimitiveState::default(),
            depth_stencil: Some(wgpu::DepthStencilState {
                format: wgpu::TextureFormat::Depth32Float,
                depth_write_enabled: Some(true),
                depth_compare: Some(wgpu::CompareFunction::Less),
                stencil: wgpu::StencilState::default(),
                bias: wgpu::DepthBiasState::default(),
            }),
            multisample: wgpu::MultisampleState::default(),
            multiview_mask: None,
            cache: None,
        });

        let target_size = wgpu::Extent3d {
            width,
            height,
            depth_or_array_layers: 1,
        };
        let color_texture = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("Renderer Color Target"),
            size: target_size,
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: output_format,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::TEXTURE_BINDING,
            view_formats: &[],
        });
        let color_view = color_texture.create_view(&wgpu::TextureViewDescriptor::default());

        let depth_texture = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("Renderer Depth Target"),
            size: target_size,
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Depth32Float,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT
                | wgpu::TextureUsages::TEXTURE_BINDING
                | wgpu::TextureUsages::COPY_SRC,
            view_formats: &[],
        });
        let depth_view = depth_texture.create_view(&wgpu::TextureViewDescriptor::default());

        Ok(Self {
            pipeline,
            camera_light,
            material,
            camera_light_buffer,
            camera_light_bind,
            shapes: Vec::new(),
            color_texture,
            color_view,
            depth_texture,
            depth_view,
            output_size: (width, height),
            output_format,
        })
    }
    pub fn add_shape(
        &mut self,
        device: &wgpu::Device,
        vertices: &[VertexRenderer],
        indices: &[u32],
        material: Material,
    ) -> anyhow::Result<()> {
        anyhow::ensure!(!vertices.is_empty(), "Shape must have vertices");
        anyhow::ensure!(!indices.is_empty(), "Shape must have indices");
        anyhow::ensure!(
            indices
                .iter()
                .all(|&index| (index as usize) < vertices.len()),
            "Shape index is outside the vertex array"
        );
        let index_count = u32::try_from(indices.len());
        let vertex_buffer = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("Shape Vertex Buffer"),
            contents: bytemuck::cast_slice(vertices),
            usage: wgpu::BufferUsages::VERTEX,
        });
        let index_buffer = device.create_buffer_init(&wgpu::util::BufferInitDescriptor {
            label: Some("Shape Index Buffer"),
            contents: bytemuck::cast_slice(indices),
            usage: wgpu::BufferUsages::INDEX,
        });
        self.shapes.push(ShapeRenderer {
            vertex_buffer,
            index_buffer,
            index_count: index_count?,
            material,
        });
        Ok(())
    }
    pub fn update_camera_light(
        &self,
        queue: &wgpu::Queue,
        camera: &Camera,
        light_pos: Vector3<f32>,
    ) {
        let uniform = CameraLightUniform {
            view_proj: camera.build_view_projection_matrix().into(),
            light_pos: [light_pos.x, light_pos.y, light_pos.z, 1.0],
        };
        queue.write_buffer(&self.camera_light_buffer, 0, bytemuck::bytes_of(&uniform));
    }
    pub fn render(&self, device: &wgpu::Device, queue: &wgpu::Queue) {
        let mut encoder = device.create_command_encoder(&wgpu::CommandEncoderDescriptor {
            label: Some("Offscreen Render Encoder"),
        });
        {
            let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("Offscreen Render Pass"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: &self.color_view,
                    resolve_target: None,
                    depth_slice: None,
                    ops: wgpu::Operations {
                        load: wgpu::LoadOp::Clear(wgpu::Color::BLACK),
                        store: wgpu::StoreOp::Store,
                    },
                })],
                depth_stencil_attachment: Some(wgpu::RenderPassDepthStencilAttachment {
                    view: &self.depth_view,
                    depth_ops: Some(wgpu::Operations {
                        load: wgpu::LoadOp::Clear(1.0),
                        store: wgpu::StoreOp::Store,
                    }),
                    stencil_ops: None,
                }),
                occlusion_query_set: None,
                timestamp_writes: None,
                multiview_mask: None,
            });
            pass.set_pipeline(&self.pipeline);
            pass.set_bind_group(0, &self.camera_light_bind, &[]);
            for shape in &self.shapes {
                pass.set_bind_group(1, &shape.material.bind_group, &[]);
                pass.set_vertex_buffer(0, shape.vertex_buffer.slice(..));
                pass.set_index_buffer(shape.index_buffer.slice(..), wgpu::IndexFormat::Uint32);
                pass.draw_indexed(0..shape.index_count, 0, 0..1);
            }
        }
        queue.submit(std::iter::once(encoder.finish()));
    }
    pub fn resize(&mut self, device: &wgpu::Device, width: u32, height: u32) -> anyhow::Result<()> {
        anyhow::ensure!(
            width > 0 && height > 0,
            "Render Dimensions must be greater than 0"
        );
        let size = wgpu::Extent3d {
            width,
            height,
            depth_or_array_layers: 1,
        };
        self.color_texture = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("Renderer Color Target"),
            size,
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: self.output_format,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT
                | wgpu::TextureUsages::TEXTURE_BINDING
                | wgpu::TextureUsages::COPY_SRC,
            view_formats: &[],
        });
        self.color_view = self
            .color_texture
            .create_view(&wgpu::TextureViewDescriptor::default());
        self.depth_texture = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("Renderer Depth Target"),
            size,
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Depth32Float,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
            view_formats: &[],
        });
        self.depth_view = self
            .depth_texture
            .create_view(&wgpu::TextureViewDescriptor::default());
        self.output_size = (width, height);
        Ok(())
    }
}
